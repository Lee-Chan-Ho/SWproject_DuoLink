import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.image_manager.repository import MediaRepository, RepositoryError, wal_supported
from app.media_api.schemas import ElementPatch, RegisterScope


def counts(store):
    with store.connection() as connection:
        return {name: connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                for name in ("contexts", "heads", "receipts", "generation_intents")}


def patch(head, element_id, asset_id):
    element = next(e for e in head.elements if e.element_id == element_id)
    return ElementPatch(owner_epoch=1, expected_head_revision=head.composition_revision,
                        element_id=element_id, expected_asset_id=element.asset_id,
                        expected_intent_hash=element.intent_hash, new_asset_id=asset_id)


def test_prepare_remains_inactive_after_reopen(repository, prepare_request):
    request = prepare_request()
    assert repository.prepare(request) == repository.prepare(request)
    reopened = MediaRepository(repository.path)
    assert counts(reopened) == dict(contexts=0, heads=0, receipts=0, generation_intents=0)
    with pytest.raises(RepositoryError, match="CONTEXT_NOT_FOUND"):
        reopened.get_head("ctx_0")
    changed = request.model_copy(update={"owner_epoch": 2})
    with pytest.raises(RepositoryError, match="SCOPE_INACTIVE"):
        reopened.prepare(changed)
    changed_body = request.body.model_copy(update={"fallback_used": not request.body.fallback_used})
    with pytest.raises(RepositoryError, match="CANDIDATE_PAYLOAD_CONFLICT"):
        reopened.prepare(request.model_copy(update={"body": changed_body}))


def test_commit_is_idempotent_and_body_conflicts_are_rejected(repository, commit_event):
    event = commit_event()
    receipt = repository.receive_commit(event)
    assert receipt == repository.receive_commit(event)
    assert counts(repository) == dict(contexts=1, heads=1, receipts=1, generation_intents=2)
    with pytest.raises(RepositoryError, match="EVENT_PAYLOAD_CONFLICT"):
        repository.receive_commit(event.model_copy(update={"context_id": "ctx_tampered"}))
    assert counts(repository)["contexts"] == 1


def test_mismatched_commit_does_not_activate(repository, commit_event):
    event = commit_event()
    with pytest.raises(RepositoryError, match="CANDIDATE_COMMIT_MISMATCH"):
        repository.receive_commit(event.model_copy(update={"payload_hash": "f" * 64}))
    assert not any(counts(repository).values())


def test_out_of_order_commits_keep_independent_context_heads(repository, commit_event):
    earlier, later = commit_event(1), commit_event(2)
    repository.receive_commit(later)
    repository.receive_commit(earlier)
    repository.receive_commit(earlier)
    assert repository.get_head("ctx_2").state_version == 2
    assert repository.get_head("ctx_1").state_version == 1
    assert counts(repository)["generation_intents"] == 4
    with pytest.raises(RepositoryError, match="CONTEXT_KEY_CONFLICT"):
        repository.receive_commit(earlier.model_copy(update={"commit_event_id": "other_event", "context_id": "other_ctx"}))


def test_receipt_failure_rolls_back_head_and_intents(repository, commit_event):
    event = commit_event()
    with repository.connection() as connection:
        connection.execute("CREATE TRIGGER simulate_crash BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT,'injected write failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="injected write failure"):
        repository.receive_commit(event)
    assert not any(counts(repository).values())
    with repository.connection() as connection:
        connection.execute("DROP TRIGGER simulate_crash")
    assert repository.receive_commit(event).status == "APPLIED"


def test_stale_cas_then_merge_preserves_other_element(repository, commit_event):
    repository.receive_commit(commit_event())
    base = repository.get_head("ctx_0")
    background = patch(base, "background", "new_background")
    character = patch(base, "character_main", "new_character")
    repository.patch_element("ctx_0", background)
    with pytest.raises(RepositoryError, match="HEAD_REVISION_CONFLICT"):
        repository.patch_element("ctx_0", character)
    merged = repository.merge_element("ctx_0", character)
    assert merged.composition_revision == 3
    assert {e.asset_id for e in merged.elements} == {"new_background", "new_character"}
    with repository.connection() as connection:
        first = connection.execute("SELECT body_json FROM compositions WHERE revision=1").fetchone()[0]
    assert '"fixture_background"' in first  # immutable snapshot survived both patches


def test_changed_same_target_is_not_overwritten(repository, commit_event):
    repository.receive_commit(commit_event())
    base = repository.get_head("ctx_0")
    repository.patch_element("ctx_0", patch(base, "character_main", "newer_character"))
    with pytest.raises(RepositoryError, match="ELEMENT_INTENT_CONFLICT"):
        repository.merge_element("ctx_0", patch(base, "character_main", "stale_character"))
    assert repository.get_head("ctx_0").elements[1].asset_id == "newer_character"


def test_concurrent_element_completions_are_merged(repository, commit_event):
    repository.receive_commit(commit_event())
    base = repository.get_head("ctx_0")
    barrier = Barrier(2)
    def complete(element_id):
        barrier.wait(timeout=5)
        return repository.merge_element("ctx_0", patch(base, element_id, "ready_" + element_id))
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(complete, name) for name in ("background", "character_main")]
        for future in futures:
            future.result(timeout=10)
    assert repository.get_head("ctx_0").composition_revision == 3
    assert {e.asset_id for e in repository.get_head("ctx_0").elements} == {"ready_background", "ready_character_main"}


def test_scope_deleted_before_commit_never_activates(repository, commit_event):
    event = commit_event()
    deleted = repository.delete_scope("scope_a", "delete_a")
    assert deleted["status"] == "DELETE_PENDING" and deleted["lifecycle_epoch"] == 2
    assert repository.delete_scope("scope_a", "delete_a")["lifecycle_epoch"] == 2
    receipt = repository.receive_commit(event)
    assert receipt.status == "CANCELLED"
    assert counts(repository) == dict(contexts=0, heads=0, receipts=1, generation_intents=0)
    with pytest.raises(RepositoryError, match="SCOPE_INACTIVE"):
        repository.register_scope(RegisterScope(scope_id="scope_a", kind="SESSION", principal_id="principal_a"))


def test_deleted_scope_blocks_head_and_cancels_registered_intents(repository, commit_event):
    event = commit_event()
    applied = repository.receive_commit(event)
    base = repository.get_head("ctx_0")
    repository.delete_scope("scope_a", "delete_a")
    assert repository.receive_commit(event) == applied  # receipt replay never reactivates it
    with pytest.raises(RepositoryError, match="SCOPE_INACTIVE"):
        repository.get_head("ctx_0")
    with pytest.raises(RepositoryError, match="SCOPE_INACTIVE"):
        repository.patch_element("ctx_0", patch(base, "background", "late_asset"))
    with repository.connection() as connection:
        assert [tuple(row) for row in connection.execute("SELECT status,cancel_version FROM generation_intents")] == [("CANCELLED", 1)] * 2


@pytest.mark.parametrize('version,supported', [((3,45,3),False),((3,50,4),False),((3,50,7),True),((3,44,6),True),((3,51,2),False),((3,51,3),True)])
def test_wal_requires_verified_fixed_sqlite(version, supported):
    assert wal_supported(version) is supported
