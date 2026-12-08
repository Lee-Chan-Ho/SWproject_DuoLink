"""Opt-in self-service binding for an authenticated Firebase email account."""
import asyncio
import hashlib

from fastapi import APIRouter, Request
from firebase_admin import firestore
from google.api_core.exceptions import GoogleAPICallError
from google.cloud.firestore_v1 import transactional
from pydantic import Field, StrictBool, ValidationError

from app.image_manager.repository import RepositoryError
from app.media_api.firebase_accounts import FirebaseAccountBinding
from app.media_api.firebase_gateway import cloud_failure
from app.media_api.schemas import ContractModel


POLICY_VERSION = 'signup-ko-v2'
POLICY_NOTICE = {
    'purpose': '회원 계정 생성과 로그인 인증',
    'items': '이메일 주소, 비밀번호',
    'retention': '회원 탈퇴 시까지. 관련 법령에 따른 보존 의무가 있는 경우에는 해당 기간까지.',
    'refusal': '동의를 거부할 수 있습니다. 동의하지 않으면 회원가입이 제한됩니다.',
}
UPDATES_NOTICE = {
    'purpose': 'DUOLINK의 출시 및 기능 업데이트 소식 발송',
    'items': '가입에 사용한 이메일 주소',
    'retention': '수신 동의를 철회하거나 계정을 탈퇴할 때까지',
    'refusal': '동의하지 않아도 가입할 수 있습니다. 언제든 내 계정에서 수신을 해지할 수 있습니다.',
}


class SignupConsent(ContractModel):
    policy_version: str = Field(min_length=1, max_length=64)
    accepted: StrictBool
    updates_accepted: StrictBool = False


def bind_signup(gateway, uid: str, updates_email: str | None = None) -> str:
    scope_id = 'scope_fb_' + hashlib.sha256(uid.encode()).hexdigest()[:32]
    try:
        binding = FirebaseAccountBinding(uid=uid, role='USER', status='ACTIVE', owner_scope_id=scope_id, owner_epoch=1, auth_epoch=0)
    except ValidationError as error:
        raise RepositoryError('ACCOUNT_BINDING_INVALID', 403) from error
    binding_ref = gateway.db.collection('accountBindings').document(uid)
    scope_ref = gateway.db.collection('ownerScopes').document(scope_id)
    consent_ref = gateway.db.collection('signupConsents').document(uid)

    @transactional
    def write(transaction):
        current = binding_ref.get(transaction=transaction)
        if current.exists:
            existing = FirebaseAccountBinding.model_validate(current.to_dict())
            if existing.uid != uid or existing.status != 'ACTIVE':
                raise RepositoryError('ACCOUNT_NOT_ACTIVE', 403)
            return 'already_registered'
        if scope_ref.get(transaction=transaction).exists or consent_ref.get(transaction=transaction).exists:
            raise RepositoryError('ACCOUNT_SCOPE_NOT_READY', 403)
        with gateway.repository.connection() as connection:
            deleted = connection.execute("SELECT 1 FROM sqlite_master WHERE name='storage_deletions'").fetchone()
            if deleted and connection.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?', (scope_id,)).fetchone():
                raise RepositoryError('ACCOUNT_SCOPE_REVOKED', 403)
            if connection.execute('SELECT 1 FROM scopes WHERE scope_id=?', (scope_id,)).fetchone():
                raise RepositoryError('ACCOUNT_SCOPE_NOT_READY', 403)
        transaction.create(binding_ref, binding.model_dump())
        transaction.create(scope_ref, {'scope_id': scope_id, 'principal_id': uid, 'kind': 'USER', 'status': 'ACTIVE',
                                       'lifecycle_epoch': 1, 'auth_epoch': 0, 'updated_at': firestore.SERVER_TIMESTAMP})
        transaction.create(consent_ref, {'schema_version': 1, 'uid': uid, 'policy_version': POLICY_VERSION,
                                         'accepted': True, 'agreed_at': firestore.SERVER_TIMESTAMP})
        if updates_email:
            subscription = gateway.db.collection('updateSubscriptions').document(uid)
            transaction.create(subscription, {'email': updates_email, 'policy_version': POLICY_VERSION,
                                               'active': True, 'agreed_at': firestore.SERVER_TIMESTAMP})
        return 'registered'

    try:
        return write(gateway.db.transaction(max_attempts=3))
    except ValidationError as error:
        raise RepositoryError('ACCOUNT_BINDING_INVALID', 403) from error
    except GoogleAPICallError as error:
        raise cloud_failure(error) from error


signup_router = APIRouter(prefix='/api/auth/signup')


@signup_router.get('/policy')
def signup_policy(request: Request):
    if request.app.state.signup_gateway is None:
        return {'enabled': False}
    return {'enabled': True, 'version': POLICY_VERSION, 'notice': POLICY_NOTICE, 'updates': UPDATES_NOTICE}


@signup_router.post('')
async def complete_signup(body: SignupConsent, request: Request):
    gateway = request.app.state.signup_gateway
    if gateway is None:
        raise RepositoryError('SIGNUP_DISABLED', 503)
    origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if request.headers.get('origin') != origin or request.headers.get('sec-fetch-site') in ('cross-site', 'same-site'):
        raise RepositoryError('SIGNUP_ORIGIN_FORBIDDEN', 403)
    if body.policy_version != POLICY_VERSION:
        raise RepositoryError('SIGNUP_POLICY_CHANGED', 409)
    if not body.accepted:
        raise RepositoryError('SIGNUP_CONSENT_REQUIRED', 422)
    header = request.headers.get('authorization', '')
    token = header.removeprefix('Bearer ')
    if token == header or not token or len(token) > 16384 or any(char.isspace() for char in token):
        raise RepositoryError('UNAUTHORIZED', 401)
    identity = await gateway.verify_identity(token)
    if identity.sign_in_provider != 'password':
        raise RepositoryError('UNAUTHORIZED', 401)
    if body.updates_accepted and not identity.email:
        raise RepositoryError('SIGNUP_EMAIL_REQUIRED', 422)
    return {'status': await asyncio.to_thread(bind_signup, gateway, identity.uid, identity.email if body.updates_accepted else None)}
