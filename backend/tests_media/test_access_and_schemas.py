import asyncio
from dataclasses import replace

import pytest
from pydantic import ValidationError

from app.image_manager.repository import RepositoryError
from app.media_api.access import MediaAccess
from starlette.requests import Request
from test_browser_asset_access import FakeVerifier, grant
from app.media_api.schemas import AssetPolicy, GameSnapshot, SceneComposition, PrepareRequest, ImageJobRequest


def test_shared_game_fixture_validates(snapshot):
    assert GameSnapshot.model_validate(snapshot).composition.logical_size.width == 1920


def test_cross_context_snapshot_is_rejected(snapshot):
    snapshot["composition"]["context_id"] = "wrong_context"
    with pytest.raises(ValidationError):
        GameSnapshot.model_validate(snapshot)


@pytest.mark.parametrize('change', ['nan', 'duplicate', 'mode'])
def test_invalid_composition_is_rejected(snapshot, change):
    body = snapshot['composition']
    if change == 'nan': body['elements'][0]['x'] = float('nan')
    if change == 'duplicate': body['elements'].append(body['elements'][0])
    if change == 'mode': body['render_mode'] = 'FULL_CG'
    with pytest.raises(ValidationError): SceneComposition.model_validate(body)


def test_new_assets_are_private_and_public_requires_separate_approvals():
    assert AssetPolicy().model_dump() == dict(visibility='PRIVATE', review_status='NOT_REQUESTED', quality_status='UNCHECKED', reuse_scope='NONE')
    with pytest.raises(ValidationError): AssetPolicy(visibility='PUBLIC')
    assert AssetPolicy(visibility='PUBLIC', review_status='APPROVED', quality_status='ACCEPTED', reuse_scope='PUBLIC')


def test_full_cg_can_prepare_an_event_intent_without_layered_elements(prepare_request):
    data = prepare_request().model_dump()
    data['body'].update(render_mode='FULL_CG',elements=[],full_cg_asset_id='fallback_event')
    data['generation_intents'] = [dict(target_element_id='full_cg',intent_hash='a'*64,
                                      purpose='EVENT',workflow_id='event_workflow',workflow_version='v1')]
    assert PrepareRequest.model_validate(data).body.render_mode == 'FULL_CG'
    data['generation_intents'][0]['target_element_id'] = 'character_main'
    with pytest.raises(ValidationError): PrepareRequest.model_validate(data)


def test_generation_request_rejects_arbitrary_workflow_and_owner_claims():
    body = dict(session_id='session_a',state_version=0,scene_id='campus',scene_revision=1,
                request_id='request_a',context_id='context_a',purpose='CHARACTER',target_element_id='character_a')
    assert ImageJobRequest.model_validate(body).reference_asset_ids == []
    for field in ('workflow', 'owner_id', 'model_path'):
        with pytest.raises(ValidationError): ImageJobRequest.model_validate({**body,field:'untrusted'})


def session_request(authorization='Bearer owner', query='', extra_headers=()):
    headers = list(extra_headers)
    if authorization is not None:
        headers.append((b'authorization', authorization.encode('ascii')))
    return Request({'type': 'http', 'method': 'GET', 'path': '/',
                    'query_string': query.encode('ascii'), 'headers': headers})


def checked_session(repository, actor, request=None, capability=None):
    access = MediaAccess(repository, FakeVerifier({'Bearer owner': actor}))
    return asyncio.run(access.session(request or session_request(), capability=capability))


def assert_session_error(repository, actor, code, status, **kwargs):
    with pytest.raises(RepositoryError) as caught:
        checked_session(repository, actor, **kwargs)
    assert (caught.value.code, caught.value.status) == (code, status)


def test_verified_session_must_match_owner_and_auth_epoch(repository):
    actor = grant()
    assert checked_session(repository, actor) == actor
    with repository.connection() as con:
        assert repository.scope(con, actor.owner_scope, epoch=actor.owner_epoch)['status'] == 'ACTIVE'
    for wrong in [replace(actor, principal_id='other'), replace(actor, auth_epoch=1)]:
        assert_session_error(repository, wrong, 'SESSION_REVOKED', 401)
    assert_session_error(repository, replace(actor, owner_scope='missing_scope'), 'SCOPE_NOT_FOUND', 404)
    repository.delete_scope('scope_a', 'delete_a')
    assert_session_error(repository, actor, 'SCOPE_INACTIVE', 409)


def test_missing_verifier_fails_closed(repository):
    with pytest.raises(RepositoryError) as caught:
        asyncio.run(MediaAccess(repository, None).session(session_request()))
    assert (caught.value.code, caught.value.status) == ('SESSION_AUTH_NOT_CONFIGURED', 503)


@pytest.mark.parametrize('authorization', [None, 'Bearer invalid'])
def test_missing_or_invalid_session_is_rejected(repository, authorization):
    assert_session_error(repository, grant(), 'UNAUTHORIZED', 401,
                         request=session_request(authorization))


def test_unverified_identity_object_is_rejected(repository):
    assert_session_error(repository, {'principal_id': 'principal_a'}, 'UNAUTHORIZED', 401)


@pytest.mark.parametrize('expires_at', [0, float('nan'), float('inf')])
def test_expired_or_nonfinite_session_is_rejected(repository, expires_at):
    assert_session_error(repository, grant(expires=expires_at), 'SESSION_EXPIRED', 401)


@pytest.mark.parametrize('owner_epoch', [0, 2])
def test_stale_or_invalid_owner_epoch_is_rejected(repository, owner_epoch):
    assert_session_error(repository, replace(grant(), owner_epoch=owner_epoch), 'SCOPE_INACTIVE', 409)


@pytest.mark.parametrize('key', ['owner_scope', 'owner_epoch', 'role', 'principal_id'])
def test_browser_identity_override_is_rejected(repository, key):
    assert_session_error(repository, grant(), 'IDENTITY_OVERRIDE_FORBIDDEN', 403,
                         request=session_request(query=key+'=untrusted'))


def test_role_header_cannot_replace_verified_capability(repository):
    request = session_request(extra_headers=((b'x-role', b'ADMIN'),))
    assert_session_error(repository, grant(), 'CAPABILITY_REQUIRED', 403,
                         request=request, capability='media:admin')
    actor = grant(caps=frozenset({'media:admin'}))
    assert checked_session(repository, actor, request=request, capability='media:admin') == actor
