"""Pinned internal recipes. This module builds graphs; it never submits GPU work."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

REGISTRY_SHA256 = '2c3bfa95518fb1c5ad51bf8ca6e7ff895c0ab80798573781c9a8dc61e1c82484'
IDENTIFIER = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
DIGEST = re.compile(r'^[a-f0-9]{64}$')


class WorkflowError(ValueError):
    pass


class Parameters(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True, allow_inf_nan=False)
    prompt: Annotated[str, Field(min_length=1, max_length=4000)] | None = None
    seed: Annotated[int, Field(ge=0, le=2**63-1)] | None = None
    denoise: Annotated[float, Field(ge=0.35, le=0.85)] | None = None


@dataclass(frozen=True)
class ResolvedReference:
    """Created by a server asset resolver after current access/quality checks, never browser input."""
    asset_id: str
    sha256: str
    access_scope: str
    access_epoch: int
    approved: bool
    active: bool

    @property
    def filename(self) -> str:
        return f'duolink_{self.sha256}.png'


@dataclass(frozen=True)
class BuiltWorkflow:
    workflow_id: str
    version: str
    purpose: str
    template_sha256: str
    graph_sha256: str
    appearance_profile: str | None
    prompt: dict
    result_quality: str = 'REVIEW_PENDING'


class WorkflowRegistry:
    @property
    def model_lock_sha256(self): return self._manifest['model_lock_sha256']

    def __init__(self, root: Path | None = None):
        self.root = (root or Path(__file__).resolve().parents[3]).resolve()
        self.directory = (self.root / 'workflows/comfyui').resolve()
        raw = (self.directory / 'registry-v1.json').read_bytes()
        if hashlib.sha256(raw).hexdigest() != REGISTRY_SHA256:
            raise WorkflowError('REGISTRY_HASH_MISMATCH')
        self._manifest = json.loads(raw)
        lock = (self.root / 'experiments/model-lock.json').read_bytes()
        if hashlib.sha256(lock).hexdigest() != self._manifest['model_lock_sha256']:
            raise WorkflowError('MODEL_LOCK_MISMATCH')
        self._recipes: dict[tuple[str, str], tuple[dict, dict]] = {}
        for entry in self._manifest['workflows']:
            path = (self.directory / entry['path']).resolve()
            if not path.is_relative_to(self.directory):
                raise WorkflowError('WORKFLOW_PATH_OUTSIDE_REGISTRY')
            raw_graph = path.read_bytes()
            if hashlib.sha256(raw_graph).hexdigest() != entry['sha256']:
                raise WorkflowError('WORKFLOW_HASH_MISMATCH')
            graph = json.loads(raw_graph)
            self._validate_graph(graph)
            key = (entry['workflow_id'], entry['version'])
            if key in self._recipes:
                raise WorkflowError('DUPLICATE_RECIPE')
            self._recipes[key] = (entry, graph)

    def _validate_graph(self, graph: dict) -> None:
        for node in graph.values():
            if node['class_type'] not in self._manifest['allowed_nodes']:
                raise WorkflowError('NODE_NOT_ALLOWED')
            for value in node['inputs'].values():
                if isinstance(value, list) and (len(value) != 2 or value[0] not in graph
                    or type(value[1]) is not int or value[1] < 0):
                    raise WorkflowError('INVALID_NODE_LINK')

    def build(self, workflow_id: str, version: str, purpose: str, *, job_id: str,
              access_scope: str, access_epoch: int, parameters: dict | None = None,
              references: dict[str, ResolvedReference] | None = None) -> BuiltWorkflow:
        if not IDENTIFIER.fullmatch(job_id) or not IDENTIFIER.fullmatch(access_scope) or type(access_epoch) is not int or access_epoch < 1:
            raise WorkflowError('INVALID_EXECUTION_CONTEXT')
        recipe = self._recipes.get((workflow_id, version))
        if recipe is None:
            raise WorkflowError('UNKNOWN_WORKFLOW_VERSION')
        entry, source = recipe
        if purpose not in entry['purposes']:
            raise WorkflowError('WORKFLOW_PURPOSE_MISMATCH')
        parameters = {} if parameters is None else parameters
        values = Parameters.model_validate(parameters).model_dump(exclude_none=True)
        if set(parameters) - set(entry['parameter_bindings']):
            raise WorkflowError('PARAMETER_NOT_ALLOWED_FOR_RECIPE')
        references = {} if references is None else references
        if set(references) != set(entry['reference_bindings']):
            raise WorkflowError('REFERENCE_ROLES_MISMATCH')
        graph = deepcopy(source)
        for name, value in values.items():
            if name == 'prompt' and not value.strip():
                raise WorkflowError('EMPTY_PROMPT')
            for node_id, input_name in entry['parameter_bindings'][name]:
                graph[node_id]['inputs'][input_name] = value
        for role, reference in references.items():
            if not isinstance(reference, ResolvedReference) or not IDENTIFIER.fullmatch(reference.asset_id) or not DIGEST.fullmatch(reference.sha256):
                raise WorkflowError('INVALID_REFERENCE')
            if reference.access_scope != access_scope or reference.access_epoch != access_epoch or not reference.approved or not reference.active:
                raise WorkflowError('REFERENCE_NOT_AUTHORIZED')
            graph[entry['reference_bindings'][role]]['inputs']['image'] = reference.filename
        for node_id, node in graph.items():
            if node['class_type'] == 'SaveImage':
                node['inputs']['filename_prefix'] = f'duolink/jobs/{job_id}/{node_id}'
        self._validate_graph(graph)
        payload = json.dumps(graph, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        return BuiltWorkflow(workflow_id, version, purpose, entry['sha256'], hashlib.sha256(payload).hexdigest(),
                             entry['appearance_profile'], graph)
