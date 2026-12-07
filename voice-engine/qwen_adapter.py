"""Restore DUOLINK rank-8, alpha-16 LoRA without training dependencies."""

import hashlib

import torch
from safetensors.torch import load
from torch import nn


class LoRALinear(nn.Module):
    def __init__(self, base, a, b):
        super().__init__()
        self.base = base
        self.register_buffer('a', a.to(device=base.weight.device, dtype=torch.float32))
        self.register_buffer('b', b.to(device=base.weight.device, dtype=torch.float32))

    def forward(self, hidden):
        delta = (hidden.float() @ self.a.T) @ self.b.T
        return self.base(hidden) + (2.0 * delta).to(hidden.dtype)


def load_adapter(model, path):
    payload = path.read_bytes()
    weights = load(payload)
    layers = model.talker.model.layers
    replacements, expected = [], set()
    for index in range(len(layers) - 2, len(layers)):
        attention = layers[index].self_attn
        for name in ('q_proj', 'v_proj'):
            prefix = f'model.layers.{index}.self_attn.{name}'
            keys = (prefix + '.a', prefix + '.b')
            expected.update(keys)
            projection = getattr(attention, name)
            a, b = (weights.get(key) for key in keys)
            if (a is None or b is None or a.shape != (8, projection.in_features)
                    or b.shape != (projection.out_features, 8)
                    or any(not weight.is_floating_point() or not torch.isfinite(weight).all() for weight in (a, b))):
                raise ValueError(f'Incompatible voice adapter tensor: {prefix}')
            replacements.append((attention, name, LoRALinear(projection, a, b)))
    if set(weights) != expected:
        raise ValueError('Incompatible voice adapter layout')
    for attention, name, layer in replacements:
        setattr(attention, name, layer)
    model.eval().requires_grad_(False)
    return hashlib.sha256(payload).hexdigest()
