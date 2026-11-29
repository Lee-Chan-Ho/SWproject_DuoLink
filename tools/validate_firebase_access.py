"""Opt-in real identity check. Tokens stay in memory; all fixture assets are temporary.

Creates verification sign-ins for two EXISTING, explicitly selected accounts.
Never changes roles/passwords, revokes sessions, or writes Firestore documents.
"""
import argparse
import asyncio
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import httpx
from PIL import Image
from firebase_admin import auth
from app.media_bootstrap import Settings
from app.main import create_app
from app.image_manager.repository import MediaRepository
from app.image_manager.compose import AssetStore
from app.media_api.firebase_gateway import FirebaseGateway


async def validate(args, folder, report):
    repo = MediaRepository(folder / 'media.sqlite')
    gateway = FirebaseGateway(args.project, repo, key_path=args.key)
    checks = report['checks']

    def check(name, passed):
        checks[name] = bool(passed)
        if not passed:
            raise RuntimeError('CHECK_FAILED')

    try:
        tokens, bindings = {}, {}
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as network:
            for role, uid in [('USER', args.user_uid), ('ADMIN', args.admin_uid)]:
                # A typo must not create a new Auth user via custom-token sign-in.
                record = await asyncio.to_thread(auth.get_user, uid, app=gateway.app)
                binding = await gateway.load_binding(uid)
                check(role + '_existing_active_binding', not record.disabled and binding is not None and binding.status == 'ACTIVE' and binding.role == role)
                bindings[role] = binding
                custom = await asyncio.to_thread(auth.create_custom_token, uid, app=gateway.app)
                response = await network.post('https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken',
                    params={'key': args.api_key}, json={'token': custom.decode(), 'returnSecureToken': True})
                check(role + '_verification_sign_in', response.status_code == 200)
                credentials = response.json()
                identity = await gateway.verify_identity(credentials['idToken'])
                check(role + '_identity_matches', identity.uid == uid)
                tokens[role] = {'Authorization': 'Bearer ' + credentials['idToken']}
                del custom, credentials, response
            for role in (tokens if args.phase == 'all' else []):
                response = await network.get(args.api + '/api/auth/session', headers=tokens[role])
                check(role + '_live_session', response.status_code == 200 and response.json()['role'] == role and response.json()['uid'] == bindings[role].uid)
                expected = 200 if role == 'ADMIN' else 403
                for suffix in ['/api/admin/media/assets', '/api/media-review/pending']:
                    response = await network.get(args.api + suffix, headers={**tokens[role], 'X-Role': 'ADMIN'})
                    check(role + '_live_' + suffix.rsplit('/', 1)[-1], response.status_code == expected)

        app = create_app(database_path=folder / 'game.sqlite3', media_settings=Settings(repo.path, generation_enabled=True, asset_directory=folder / 'assets'), session_verifier=gateway.verifier)
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            store = AssetStore(repo, folder / 'assets')
            data = io.BytesIO(); Image.new('RGB', (8, 8), '#524858').save(data, format='PNG')
            for role, binding in bindings.items():
                output = store.write_output('verification' + role, 'image', data.getvalue(), require_alpha=False, expected_size=(8, 8))
                with repo.transaction() as con:
                    con.execute('''INSERT INTO media_assets(asset_id,owner_scope,owner_epoch,purpose,intent_hash,semantic_json,style_id,
                        file_path,sha256,bytes,width,height,mode,quality_status,reuse_scope)
                        VALUES(?,?,?,'BACKGROUND','verification','{}','synthetic',?,?,?,?,?,?,'ACCEPTED','OWNER')''',
                        ('fixture_' + role, binding.owner_scope_id, binding.owner_epoch,
                         *[output[key] for key in ('file_path', 'sha256', 'bytes', 'width', 'height', 'mode')]))
            check('anonymous_denied', (await client.get('/api/assets')).status_code == 401)
            for role in tokens:
                own = '/api/assets/fixture_' + role
                other = '/api/assets/fixture_' + ('ADMIN' if role == 'USER' else 'USER')
                response = await client.get(own, headers=tokens[role])
                check(role + '_own_metadata', response.status_code == 200 and 'owner' in response.json())
                response = await client.get(own + '/content', headers=tokens[role])
                check(role + '_own_png', response.status_code == 200 and response.content.startswith(b'\x89PNG') and response.headers['cache-control'] == 'private, no-store')
                check(role + '_other_private_metadata_denied', (await client.get(other, headers=tokens[role])).status_code == 404)
                check(role + '_other_private_png_denied', (await client.get(other + '/content', headers=tokens[role])).status_code == 404)
            check('scope_spoof_denied', (await client.get('/api/assets?owner_scope=forged', headers=tokens['USER'])).status_code == 403)
            response = await client.get('/api/admin/media/assets/fixture_USER/content', headers=tokens['ADMIN'])
            check('admin_original_access', response.status_code == 200)
            response = await client.get('/api/admin/media/audit', headers=tokens['ADMIN'])
            check('admin_original_audited', response.status_code == 200 and any(event['actor_id'] == args.admin_uid and event['asset_id'] == 'fixture_USER' for event in response.json()['events']))
            with repo.transaction() as con:
                con.execute("UPDATE media_assets SET visibility='PUBLIC',share_approved=1,reuse_scope='PUBLIC' WHERE asset_id='fixture_ADMIN'")
            response = await client.get('/api/assets/fixture_ADMIN', headers=tokens['USER'])
            check('shared_projection_hides_owner', response.status_code == 200 and 'owner' not in response.json() and 'prompt' not in response.text)
            with repo.transaction() as con:
                con.execute("UPDATE media_assets SET visibility='PRIVATE',share_approved=0,reuse_scope='OWNER',version=version+1 WHERE asset_id='fixture_ADMIN'")
            check('share_revocation_enforced', (await client.get('/api/assets/fixture_ADMIN/content', headers=tokens['USER'])).status_code == 404)
    finally:
        gateway.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--key', type=Path, required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--api-key', required=True, help='Public Firebase web API key')
    parser.add_argument('--user-uid', required=True); parser.add_argument('--admin-uid', required=True)
    parser.add_argument('--api', default='http://127.0.0.1:8010')
    parser.add_argument('--phase', choices=['all', 'assets'], default='all', help='Use assets to continue without repeating passed live API checks.')
    args = parser.parse_args()
    if not args.run:
        parser.error('Explicit --run required: creates verification sign-ins for existing accounts.')
    url = urlparse(args.api)
    if url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost') or url.path not in ('', '/') or url.username or url.password or url.query or url.fragment:
        parser.error('API must be a local loopback HTTP origin.')
    if args.user_uid == args.admin_uid:
        parser.error('Two different existing accounts required.')
    args.api = args.api.rstrip('/')
    report = {'checks': {}, 'phase': args.phase, 'firestore_writes': 0, 'gpu_used': False, 'tokens_saved': False}
    try:
        with TemporaryDirectory(prefix='duolink-access-') as temp:
            asyncio.run(validate(args, Path(temp), report))
        report['status'] = 'PASSED'
    except Exception as error:
        # No response bodies, tokens, key contents or account identifiers in reports.
        report.update(status='FAILED', code=getattr(error, 'code', type(error).__name__))
        if error.__cause__:
            report['cause_type'] = type(error.__cause__).__name__
            message = str(error.__cause__).lower()
            report['clock_skew_suspected'] = 'too early' in message or 'clock' in message
    report['temporary_fixtures_removed'] = True
    output = ROOT / ('.local/firebase/access-validation-' + args.phase + '.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['status'] == 'PASSED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
