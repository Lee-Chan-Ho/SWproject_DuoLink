"""Stage selected authored voice clips, then explicitly publish the approved pack."""
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.services.story_artwork import firestore_client
from app.services.story_voice import CATALOG, COLLECTION, MANIFEST, MAX_BYTES, LocalStoryVoice, checked_wav, line_key


def authored_lines():
    policy = json.loads((ROOT / 'game_data/scenarios/duolink_final/1/story_policy.json').read_text(encoding='utf-8'))
    lines = {outcome['canonical_reply'] for event in policy['events'].values() for outcome in event['outcomes'].values()
             if outcome.get('canonical_reply')}
    state = ast.parse((ROOT / 'backend/app/schemas/final_state.py').read_text(encoding='utf-8'))
    lines.add(next(ast.literal_eval(node.value) for node in ast.walk(state)
                   if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
                   and node.target.id == 'opening_reply' and node.value is not None))
    api = ast.parse((ROOT / 'backend/app/api/final_sessions.py').read_text(encoding='utf-8'))
    preview = next(node for node in api.body if isinstance(node, ast.AsyncFunctionDef) and node.name == 'account_npc_voice_preview')
    lines.add(next(ast.literal_eval(node.args[0]) for node in ast.walk(preview) if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Name) and node.func.id == 'heroine_voice_response'))
    return lines


def stage(inventory, pack, selected):
    source = inventory.resolve().parent
    approved = authored_lines()
    data = json.loads(inventory.read_text(encoding='utf-8'))
    clips = data['clips']
    eligible = {clip['file'] for clip in clips}
    if not selected or not selected <= eligible:
        raise ValueError('Select exact filenames from the reviewed inventory')
    assets = []
    mapping = []
    for clip in clips:
        if clip['file'] not in selected:
            continue
        text = clip['text'] if 'text' in clip else data['scenes'][clip['scene']]['text']
        path = (source / clip['file']).resolve()
        if not path.is_relative_to(source) or text not in approved or path.stat().st_size > MAX_BYTES:
            raise ValueError(f'Invalid or non-authored clip: {path.name}')
        audio = checked_wav(path.read_bytes(), clip['sha256'], path.stat().st_size)
        filename = sha256(audio).hexdigest() + '.wav'
        assets.append((filename, audio))
        mapping.append({'text': text, 'sha256': clip['sha256'], 'file': filename})
    if len({item['text'] for item in mapping}) != len(mapping):
        raise ValueError('Select only one clip per line')
    pack.mkdir(parents=True, exist_ok=True)
    for filename, data in assets:
        (pack / filename).write_bytes(data)
    temporary = pack / (MANIFEST + '.tmp')
    temporary.write_text(json.dumps({'schema': 1, 'clips': mapping}, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(pack / MANIFEST)
    return len(mapping)


def publish(pack, db):
    local = LocalStoryVoice(pack)
    authored = {line_key(line): line for line in authored_lines()}
    if not local.items or not set(local.items) <= authored.keys():
        raise ValueError('Pack must contain approved authored lines only')
    catalog = db.collection(COLLECTION).document(CATALOG)
    clips = {}
    for key, (_, digest) in local.items.items():
        wav = local.find(authored[key])
        document = catalog.collection('audio').document(digest)
        document.set({'wav': wav}, timeout=20)
        checked_wav((document.get(timeout=10).to_dict() or {}).get('wav'), digest, len(wav))
        clips[key] = {'sha256': digest, 'size': len(wav)}
    catalog.set({'schema': 1, 'clips': clips}, timeout=20)
    if (catalog.get(timeout=10).to_dict() or {}).get('clips') != clips:
        raise ValueError('Cloud voice manifest verification failed')
    return len(clips)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest='stage', required=True)
    staging = stages.add_parser('stage')
    staging.add_argument('--inventory', required=True, type=Path)
    staging.add_argument('--pack', required=True, type=Path)
    staging.add_argument('--clip', action='append', required=True, help='Exact filename approved by listening; repeat per clip')
    upload = stages.add_parser('publish')
    upload.add_argument('--pack', required=True, type=Path)
    args = parser.parse_args()
    if args.stage == 'stage':
        count = stage(args.inventory, args.pack, set(args.clip))
    else:
        key = os.environ['GOOGLE_APPLICATION_CREDENTIALS']
        project = os.environ['DUOLINK_FIREBASE_PROJECT_ID']
        count = publish(args.pack, firestore_client(key, project))
    print(f'{args.stage}: {count} authored voice clips')
