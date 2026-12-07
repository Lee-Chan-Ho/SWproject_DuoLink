"""Project verified worker outputs into the owning final-game scene only."""
from hashlib import sha256

from app.image_manager.compose import AssetStore
from app.image_manager.repository import RepositoryError
from app.media_api.schemas import SemanticScene
from app.workers.generation_store import OPEN

WAITING = frozenset(OPEN) - {'TIMED_OUT'}


def local_slots(assets: AssetStore, owner, session_id, scene):
    if scene['remote']:
        return {}, False
    slots = {}
    pending = False
    repository = assets.repository
    with repository.connection() as connection:
        connection.execute('BEGIN')
        scope = repository.scope(connection, owner.scope, epoch=owner.epoch)
        if scope['principal_id'] != owner.uid:
            return slots, pending
        contexts = connection.execute('''SELECT c.context_id,p.scene_json FROM contexts c
            JOIN candidate_plans p ON p.candidate_id=c.candidate_id
            WHERE c.session_id=? AND c.scene_revision=? AND c.owner_scope=? AND c.owner_epoch=?
            AND (c.state_version < ? OR (c.state_version=? AND c.context_id=?))
            AND EXISTS(SELECT 1 FROM generation_intents i WHERE i.context_id=c.context_id)
            ORDER BY c.state_version DESC,c.context_id''',
            (session_id, scene['scene_revision'], owner.scope, owner.epoch,
             scene['state_version'], scene['state_version'], scene['context_id'])).fetchall()
        for context in contexts:
            current = context['context_id'] == scene['context_id']
            found, waiting = _context_slots(connection, repository, context, owner, scene, current)
            pending |= waiting
            for slot, row in found.items():
                slots.setdefault(slot, row)
    return slots, pending


def _context_slots(connection, repository, context, owner, scene, current):
    slots = {}
    pending = False
    approved = SemanticScene.model_validate_json(context['scene_json'])
    if not approved.generation_allowed or any(getattr(approved, key) != scene[key]
            for key in ('location_id', 'time_of_day', 'event_id', 'ending_id')):
        return slots, pending
    head = repository._head(connection, context['context_id'], owner.epoch)
    if head.render_mode == 'FULL_CG' and not current:
        return slots, pending
    targets = {element.element_id: element for element in head.elements if element.visible}
    rows = connection.execute('''SELECT i.status AS intent_status,i.element_id,i.intent_hash AS required_hash,
        j.status AS job_status,a.* FROM generation_intents i
        LEFT JOIN generation_jobs j ON j.job_id=i.job_id
        LEFT JOIN media_assets a ON a.job_id=j.job_id AND a.owner_scope=i.owner_scope AND a.owner_epoch=i.owner_epoch
        WHERE i.context_id=? AND i.owner_scope=? AND i.owner_epoch=? AND i.status!='CANCELLED'
        AND (j.job_id IS NULL OR j.expected_cancel_version=i.cancel_version)
        ORDER BY i.element_id,a.asset_id''', (context['context_id'], owner.scope, owner.epoch))
    for row in rows:
        if row['intent_status'] in WAITING and (row['job_status'] is None or row['job_status'] in WAITING):
            pending = True
        if (row['job_status'] not in ('REVIEW_PENDING', 'READY') or row['lifecycle'] != 'ACTIVE'
                or row['quality_status'] not in ('REVIEW_PENDING', 'ACCEPTED')
                or row['visibility'] != 'PRIVATE' or row['intent_hash'] != row['required_hash']):
            continue
        if head.render_mode == 'FULL_CG':
            if row['element_id'] == 'full_cg' and row['purpose'] == 'EVENT' and scene['cg_id']:
                slots['cg'] = row
            continue
        target = targets.get(row['element_id'])
        if target is None or target.intent_hash != row['required_hash']:
            continue
        if target.layer == 'BACKGROUND' and row['purpose'] == 'BACKGROUND':
            slots.setdefault('background', row)
        if (target.layer == 'CHARACTER' and row['purpose'] in ('CHARACTER', 'CHARACTER_VARIANT')
                and row['transparent'] and row['element_id'] == scene['character_id']
                and any(character.character_id == scene['character_id']
                        and character.appearance_id == scene['appearance_id']
                        and character.outfit_id == scene['outfit_id'] and character.emotion == scene['emotion']
                        and character.pose == scene['pose_id'] for character in approved.characters)):
            slots['character'] = row
    return slots, pending


def local_image(assets: AssetStore, row):
    try:
        path = assets._path(row['file_path'])
        if not 0 < row['bytes'] <= 32 * 1024 * 1024:
            return None
        with path.open('rb') as file:
            content = file.read(row['bytes'] + 1)
        if (len(content) == row['bytes'] and content.startswith(b'\x89PNG\r\n\x1a\n')
                and sha256(content).hexdigest() == row['sha256']):
            return content
    except (OSError, RepositoryError):
        return None
