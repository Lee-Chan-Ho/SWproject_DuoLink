"""Queue a private background for a confirmed final-story scene transition."""
import logging
from sqlite3 import Error as DatabaseError

from pydantic import ValidationError

from app.image_manager.generation_models import ComposeRequest, GenerationSpec
from app.image_manager.repository import RepositoryError, digest
from app.image_manager.workflow_registry import WorkflowError
from app.media_api.schemas import CommitEvent, CompositionBody, CompositionElement, SemanticScene
from app.services.final_scene import final_scene
from app.services.story_artwork import ArtworkUnavailable, configured_artwork, scene_slots


logger = logging.getLogger(__name__)


def enqueue_background(services, owner, previous, current, bundle):
    scene = final_scene(current, bundle, generation_enabled=True)
    if not scene['generation_allowed']:
        return
    key = {name: scene[name] for name in ('location_id', 'time_of_day', 'event_id')}
    prior = final_scene(previous, bundle)
    if all(prior[name] == value for name, value in key.items()):
        return
    scene_id = 'auto_bg_' + digest(key)
    repository = services.repository
    try:
        artwork = configured_artwork() if scene['cg_id'] else None
        if artwork is not None and 'cg' in scene_slots(scene, artwork.items()):
            return
        with repository.connection() as connection:
            scope = repository.scope(connection, owner.scope, epoch=owner.epoch)
            if scope['principal_id'] != owner.uid:
                return
            existing = connection.execute('''SELECT 1 FROM contexts WHERE session_id=? AND scene_id=?
                AND scene_revision=? AND owner_scope=? AND owner_epoch=? LIMIT 1''',
                (current.session_id, scene_id, current.scene.revision, owner.scope, owner.epoch)).fetchone()
            if existing:
                return
        location = next((item for item in bundle.locations if item.location_id == scene['location_id']), None)
        event = next((item for item in bundle.events if item.event_id == scene['event_id']), None)
        if location is None or event is None:
            return
        context = dict(session_id=current.session_id, state_version=current.state_version,
                       scene_id=scene_id, scene_revision=current.scene.revision)
        target = CompositionElement(element_id='background', asset_id='final_background_fallback',
                                    layer='BACKGROUND', anchor='center', x=0.5, y=0.5, scale=1.0,
                                    reference_height=1080.0, z_index=0, visible=True)
        prompt = (f'Cinematic photorealistic wide shot in South Korea. Location: {location.name}. '
                  f'Scene context: {event.title}. Afternoon daylight, realistic details, no people, no overlay, no watermark.')
        plan = services.composer.prepare(ComposeRequest(
            candidate_id='scene_bg_' + scene['context_id'], owner_scope=owner.scope, owner_epoch=owner.epoch,
            scene=SemanticScene(**context, **key, ending_id=None, characters=[], generation_allowed=True),
            body=CompositionBody(**context, render_mode='LAYERED', elements=[target], full_cg_asset_id=None),
            generation=[GenerationSpec(element_id=target.element_id, purpose='BACKGROUND', workflow_id='zimage-scene',
                        parameters={'prompt': prompt, 'seed': int(digest(key)[:8], 16)})],
        ))
        repository.receive_commit(CommitEvent(
            **context, context_id=scene['context_id'], commit_event_id='scene_bg_' + scene['context_id'],
            candidate_id=plan['prepared'].candidate_id, payload_hash=plan['prepared'].payload_hash,
            owner_scope=owner.scope, owner_epoch=owner.epoch, generation_intents=plan['request'].generation_intents,
        ))
    except (ArtworkUnavailable, DatabaseError, OSError, RepositoryError, ValidationError, WorkflowError) as error:
        logger.warning('Final scene generation was skipped (%s)', getattr(error, 'code', type(error).__name__))
