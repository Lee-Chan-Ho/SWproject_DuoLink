import json
from pathlib import Path

import pytest

from app.image_manager.repository import MediaRepository
from app.media_api.schemas import CommitEvent, CompositionBody, GenerationIntent, PrepareRequest, RegisterScope


@pytest.fixture
def snapshot():
    path = Path(__file__).resolve().parents[2] / "contracts/fixtures/game-snapshot.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def repository(tmp_path):
    store = MediaRepository(tmp_path / "media.sqlite")
    store.register_scope(RegisterScope(scope_id="scope_a", kind="SESSION", principal_id="principal_a"))
    return store


@pytest.fixture
def prepare_request(snapshot):
    def factory(state=0, candidate_id=None):
        value = {key: value for key, value in snapshot["composition"].items()
                 if key not in ("context_id", "composition_id", "composition_revision")}
        value["state_version"] = state
        body = CompositionBody.model_validate(value)
        intents = [GenerationIntent(target_element_id=e.element_id, intent_hash=e.intent_hash,
                                    purpose=e.layer, workflow_id="fixture_workflow", workflow_version="v1")
                   for e in body.elements]
        return PrepareRequest(candidate_id=candidate_id or f"candidate_{state}", owner_scope="scope_a",
                              owner_epoch=1, body=body, generation_intents=intents)
    return factory


@pytest.fixture
def commit_event(repository, prepare_request):
    def factory(state=0):
        prepared = prepare_request(state)
        candidate = repository.prepare(prepared)
        return CommitEvent(commit_event_id=f"event_{state}", context_id=f"ctx_{state}",
                           candidate_id=candidate.candidate_id, payload_hash=candidate.payload_hash,
                           owner_scope=prepared.owner_scope, owner_epoch=prepared.owner_epoch,
                           session_id=prepared.body.session_id, state_version=state,
                           scene_id=prepared.body.scene_id, scene_revision=prepared.body.scene_revision,
                           generation_intents=prepared.generation_intents)
    return factory
