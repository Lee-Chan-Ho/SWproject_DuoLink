from dataclasses import replace
import shutil

import pytest
from pydantic import ValidationError

from app.image_manager.workflow_registry import ResolvedReference, WorkflowError, WorkflowRegistry


def build(registry, workflow='zimage-character', purpose='CHARACTER', **kwargs):
    return registry.build(workflow, 'v1', purpose, job_id='job_1', access_scope='owner_1', access_epoch=1, **kwargs)


def reference():
    return ResolvedReference('ref_1', 'a' * 64, 'owner_1', 1, True, True)


def test_recipes_cover_all_purposes_without_exposing_graph_mutation():
    registry = WorkflowRegistry()
    for workflow, purpose, refs in [('zimage-scene','BACKGROUND',{}), ('zimage-scene','EVENT',{}),
        ('zimage-character','CHARACTER',{}), ('zimage-variant','CHARACTER_VARIANT',{'reference': reference()}),
        ('birefnet-rgba','POSTPROCESS',{'reference':reference()}), ('layer-composite','POSTPROCESS',{'background':reference(),'character':reference()})]:
        result = build(registry, workflow, purpose, references=refs)
        assert result.result_quality == 'REVIEW_PENDING'
        for node in result.prompt.values():
            if node['class_type'] == 'SaveImage':
                assert node['inputs']['filename_prefix'].startswith('duolink/jobs/job_1/')


def test_builds_are_isolated_and_reproducible():
    registry = WorkflowRegistry()
    one = build(registry, parameters={'prompt':'장면 설명', 'seed':42})
    two = build(registry, parameters={'prompt':'장면 설명', 'seed':42})
    assert one.graph_sha256 == two.graph_sha256
    one.prompt['1']['inputs']['unet_name'] = 'changed'
    assert two.prompt['1']['inputs']['unet_name'] == 'z_image_turbo_bf16.safetensors'
    assert build(registry).prompt['1']['inputs']['unet_name'] == two.prompt['1']['inputs']['unet_name']


@pytest.mark.parametrize('parameters', [{'nodes':{}},{'unet_name':'other'},{'image':'../secret.png'}, {'width':8192}, {'steps':200}, {'seed':True}, {'seed':-1}, {'prompt':' '*3}, {'denoise':float('nan')}])
def test_rejects_arbitrary_or_out_of_bounds_inputs(parameters):
    with pytest.raises((WorkflowError,ValidationError)):
        build(WorkflowRegistry(), parameters=parameters)


def test_rejects_wrong_recipe_purpose_and_version():
    registry = WorkflowRegistry()
    with pytest.raises(WorkflowError, match='PURPOSE'):
        build(registry, purpose='EVENT')
    with pytest.raises(WorkflowError, match='UNKNOWN'):
        registry.build('zimage-character','v2','CHARACTER',job_id='j',access_scope='o',access_epoch=1)


@pytest.mark.parametrize('change', [{'access_epoch':2},{'access_scope':'other'},{'approved':False},{'active':False},{'sha256':'../file'}])
def test_references_require_current_access_quality_and_content_address(change):
    with pytest.raises(WorkflowError):
        build(WorkflowRegistry(),'zimage-variant','CHARACTER_VARIANT',references={'reference':replace(reference(),**change)})


def test_variant_uses_resolved_reference_and_bounded_denoise():
    result = build(WorkflowRegistry(),'zimage-variant','CHARACTER_VARIANT',parameters={'denoise':0.85},references={'reference':reference()})
    assert result.prompt['16']['inputs']['image'] == 'duolink_' + 'a'*64 + '.png'
    assert result.prompt['8']['inputs']['denoise'] == 0.85
    with pytest.raises(WorkflowError, match='REFERENCE_ROLES'):
        build(WorkflowRegistry(),'birefnet-rgba','POSTPROCESS')


# Every pinned input is checked independently using disposable fixture copies.
INTEGRITY_CASES = [('experiments/model-lock.json', 'MODEL_LOCK_MISMATCH'), ('workflows/comfyui/registry-v1.json', 'REGISTRY_HASH_MISMATCH'), ('workflows/comfyui/scene/zimage-scene-v1.json', 'WORKFLOW_HASH_MISMATCH'), ('workflows/comfyui/character/zimage-portrait-birefnet-v1.json', 'WORKFLOW_HASH_MISMATCH'), ('workflows/comfyui/character_variant/zimage-img2img-v1.json', 'WORKFLOW_HASH_MISMATCH'), ('workflows/comfyui/postprocess/birefnet-rgba-v1.json', 'WORKFLOW_HASH_MISMATCH'), ('workflows/comfyui/postprocess/layer-composite-v1.json', 'WORKFLOW_HASH_MISMATCH')]


def copy_registry_fixture(tmp_path):
    source = WorkflowRegistry().root
    shutil.copytree(source/'workflows', tmp_path/'workflows')
    (tmp_path/'experiments').mkdir()
    shutil.copy(source/'experiments/model-lock.json', tmp_path/'experiments/model-lock.json')


@pytest.mark.parametrize('target,code', INTEGRITY_CASES)
def test_rejects_tampered_graph_registry_or_model_lock(tmp_path, target, code):
    copy_registry_fixture(tmp_path)
    with (tmp_path/target).open('ab') as stream:
        stream.write(b' ')
    with pytest.raises(WorkflowError) as caught:
        WorkflowRegistry(tmp_path)
    assert str(caught.value) == code


@pytest.mark.parametrize('target,code', INTEGRITY_CASES)
def test_missing_pinned_file_preserves_file_not_found_error(tmp_path, target, code):
    copy_registry_fixture(tmp_path)
    missing = tmp_path/target
    missing.unlink()
    with pytest.raises(FileNotFoundError) as caught:
        WorkflowRegistry(tmp_path)
    assert caught.value.filename == str(missing)
