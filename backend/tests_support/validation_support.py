"""Validation-only helpers, reusing role A's existing synthetic verifier and PNG fixture."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent.parent/'tests_media'))
from test_browser_asset_access import FakeVerifier, grant
from test_generation_api import compose_body
from test_generation_lifecycle import FakeComfy
from app.image_manager.compose import AssetStore, SceneComposer
from app.image_manager.repository import MediaRepository
from app.image_manager.workflow_registry import WorkflowRegistry
from app.media_api.reviews import ReviewService
from app.media_api.schemas import RegisterScope, CommitEvent
from app.image_manager.generation_models import ComposeRequest
from app.workers.generation_store import GenerationQueue
from app.workers.generation import GenerationWorker
from app.media_bootstrap import Settings

INTERNAL = {'Authorization': 'Bearer poc-internal-synthetic'}
REVIEW = {'Authorization': 'Bearer poc-review-synthetic'}
OWNER = {'Authorization': 'Bearer poc-owner-synthetic'}
OTHER = {'Authorization': 'Bearer poc-other-synthetic'}
ADMIN = {'Authorization': 'Bearer poc-admin-synthetic'}


def verifier():
    return FakeVerifier({OWNER['Authorization']: grant(),
                         OTHER['Authorization']: grant('principal_b', 'scope_b'),
                         ADMIN['Authorization']: grant(caps=frozenset({'media:admin', 'media:review'}))})


def settings(directory):
    return Settings(directory/'media.sqlite3', internal_token='poc-internal-synthetic',
                    reviewer_token='poc-review-synthetic', generation_enabled=True,
                    asset_directory=directory/'assets', journal_mode='DELETE')


def snapshot():
    return json.loads((ROOT/'contracts/fixtures/game-snapshot.json').read_text(encoding='utf-8'))


def seed_asset(directory):
    """Create only the existing generated PNG fixture with a fake Comfy transport."""
    s = settings(directory)
    repository = MediaRepository(s.database_path)
    repository.register_scope(RegisterScope(scope_id='scope_a', kind='SESSION', principal_id='principal_a'))
    repository.register_scope(RegisterScope(scope_id='scope_b', kind='SESSION', principal_id='principal_b'))
    registry = WorkflowRegistry()
    assets = AssetStore(repository, s.asset_directory)
    queue = GenerationQueue(repository)
    request = compose_body(snapshot())
    request['candidate_id'] = 'candidate_seed'
    request['scene']['session_id'] = request['body']['session_id'] = 'seed_session'
    prepared = SceneComposer(repository, registry, assets).prepare(ComposeRequest.model_validate(request))
    candidate, req = prepared['prepared'], prepared['request']
    event = CommitEvent(**{k:getattr(req.body,k) for k in ('session_id','state_version','scene_id','scene_revision')},
                        commit_event_id='seed_event', context_id='seed_context', candidate_id=candidate.candidate_id,
                        payload_hash=candidate.payload_hash, owner_scope='scope_a', owner_epoch=1,
                        generation_intents=req.generation_intents)
    repository.receive_commit(event)
    queue.synchronize(context_id=event.context_id)
    client = FakeComfy()
    worker = GenerationWorker(queue, registry, assets, client)
    assert worker.tick() == 'RUNNING'
    assert worker.tick() == 'REVIEW_PENDING'
    with repository.connection() as con:
        row = dict(con.execute('SELECT * FROM media_assets').fetchone())
    return {'asset_id':row['asset_id'], 'review_id':'seed_quality', 'expected_asset_version':row['version'],
            'action':'QUALITY', 'decision':'APPROVE', 'reason':'Existing synthetic fixture reviewed',
            'checks':{'scene_fit':True, 'composition':True, 'style':True}}


class DeterministicProvider:
    context = 4096
    def __init__(self): self.calls = 0
    def generate(self, messages, response_model):
        self.calls += 1
        # Deliberately proposes movement without consent. Resolver/Director must
        # reject it for ordinary free chat; a successful reply is still committed.
        return response_model.model_validate(dict(player_intent='CHAT', character_reaction='NONE',
            emotion='neutral', reply='\uc548\ub155\ud558\uc138\uc694. \uc624\ub298\uc740 \uc5b4\ub5a4 \uc774\uc57c\uae30\ub97c \ub098\ub20c\uae4c\uc694?',
            action={'type':'MOVE','target_id':'location_02'}, event_outcome=None))