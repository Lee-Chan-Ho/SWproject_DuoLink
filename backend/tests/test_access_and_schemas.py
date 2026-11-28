import pytest
from pydantic import ValidationError

from app.image_manager.repository import RepositoryError
from app.media_api.access import VerifiedPrincipal, require_owner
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


def test_verified_principal_must_match_owner_and_auth_epoch(repository):
    principal = VerifiedPrincipal('principal_a', 'SESSION', 0, frozenset({'scope_a'}))
    assert require_owner(repository, principal, 'scope_a')['status'] == 'ACTIVE'
    for wrong in [VerifiedPrincipal('other','SESSION',0,frozenset({'scope_a'})),
                  VerifiedPrincipal('principal_a','SESSION',1,frozenset({'scope_a'})),
                  VerifiedPrincipal('principal_a','SESSION',0,frozenset())]:
        with pytest.raises(RepositoryError, match='NOT_FOUND'): require_owner(repository, wrong, 'scope_a')
    repository.delete_scope('scope_a', 'delete_a')
    with pytest.raises(RepositoryError, match='NOT_FOUND'): require_owner(repository, principal, 'scope_a')
