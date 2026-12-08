"""Explicit Responses API provider. No retries, fallback or remote conversation state."""
import json
import logging
import math
import os
import re
from pathlib import Path
from threading import BoundedSemaphore
import time
from contextvars import ContextVar

import httpx
from pydantic import ValidationError

from app.schemas.story_ai import StoryAIResponse
from app.services.ollama_provider import StoryAIInvalidResponse, StoryAIUnavailable, StoryAIContextTooLarge

logger = logging.getLogger(__name__)
api_purpose=ContextVar('openai_api_purpose',default='story')
MODELS = {
    'gpt-6.1-terra': {'none', 'low', 'medium', 'high', 'xhigh', 'max'},
    'gpt-6.2-sol': {'low', 'medium', 'high', 'xhigh', 'max'},
    'gpt-6-luna': {'none', 'low', 'medium', 'high', 'xhigh', 'max'},
}
OPENAI_ENV = (
    'OPENAI_API_KEY', 'DUOLINK_OPENAI_MODEL', 'DUOLINK_OPENAI_REASONING_EFFORT',
    'DUOLINK_OPENAI_TIMEOUT', 'DUOLINK_OPENAI_MAX_OUTPUT_TOKENS',
    'DUOLINK_OPENAI_HISTORY_TURNS',
    'DUOLINK_MODERATION',
)


class OpenAIConfigurationError(ValueError):
    pass


class OpenAIProviderError(StoryAIUnavailable):
    def __init__(self, reason):
        self.reason = reason
        super().__init__('OpenAI provider unavailable')


class OpenAIOutputError(StoryAIInvalidResponse):
    def __init__(self, reason):
        self.reason = reason
        super().__init__('OpenAI output rejected')


def strict_schema(model):
    """Translate Pydantic defaults and const to the documented strict subset."""
    def convert(node):
        if isinstance(node, list):
            return [convert(item) for item in node]
        if not isinstance(node, dict):
            return node
        result = {}
        for key, value in node.items():
            if key in {'default', 'title'}:
                continue
            if key == 'const':
                result['enum'] = [value]
            elif key in {'properties', '$defs'}:
                result[key] = {name: convert(schema) for name, schema in value.items()}
            elif key in {'anyOf', 'items'}:
                result[key] = convert(value)
            elif key in {'type', 'enum', '$ref', 'required', 'additionalProperties',
                         'description', 'minLength', 'maxLength', 'pattern', 'format',
                         'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum',
                         'multipleOf', 'minItems', 'maxItems'}:
                result[key] = value
            else:
                raise OpenAIConfigurationError('Unsupported proposal schema keyword')
        if result.get('type') == 'object':
            if result.get('additionalProperties') is not False:
                raise OpenAIConfigurationError('Proposal objects must forbid extra fields')
            result['required'] = list(result.get('properties', {}))
        return result
    schema = convert(model.model_json_schema())
    if schema.get('type') != 'object' or 'anyOf' in schema:
        raise OpenAIConfigurationError('Proposal root must be an object')
    return schema


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate output field')
        result[key] = value
    return result


class OpenAIProvider:
    context = 16384  # Bounded application prompt budget, not the model's full window.
    supports_discussion = True
    allow_dialogue_repair = True
    constrain_proposal = True

    def __init__(self, *, api_key=None, model=None, reasoning_effort=None,
                 timeout=None, max_output_tokens=None, transport=None):
        self._key = (os.getenv('OPENAI_API_KEY', '') if api_key is None else api_key).strip()
        if not self._key or any(ord(char) < 33 for char in self._key):
            raise OpenAIConfigurationError('OPENAI_API_KEY is required in the Backend environment')
        self.model = model or os.getenv('DUOLINK_OPENAI_MODEL', 'gpt-6.1-terra')
        self.reasoning_effort = reasoning_effort or os.getenv('DUOLINK_OPENAI_REASONING_EFFORT', 'low')
        if self.model not in MODELS or self.reasoning_effort not in MODELS[self.model]:
            raise OpenAIConfigurationError('Unsupported OpenAI model/reasoning combination')
        try:
            self.timeout = float(timeout if timeout is not None else os.getenv('DUOLINK_OPENAI_TIMEOUT', '60'))
            self.max_output_tokens = int(max_output_tokens if max_output_tokens is not None
                                         else os.getenv('DUOLINK_OPENAI_MAX_OUTPUT_TOKENS', '2048'))
        except (ValueError, TypeError):
            raise OpenAIConfigurationError('Invalid OpenAI timeout or output budget') from None
        if not math.isfinite(self.timeout) or not 1 <= self.timeout <= 300 or not 256 <= self.max_output_tokens <= 16384:
            raise OpenAIConfigurationError('OpenAI timeout/output budget outside supported bounds')
        self._transport = transport
        try:self.history_turns=int(os.getenv('DUOLINK_OPENAI_HISTORY_TURNS','12'))
        except ValueError:raise OpenAIConfigurationError('Invalid OpenAI history budget') from None
        if not 1<=self.history_turns<=15:raise OpenAIConfigurationError('OpenAI history outside 1..15 turns')
        self._slot = BoundedSemaphore(1)

    def generate(self, messages, response_model=StoryAIResponse):
        schema = strict_schema(response_model)
        # Preserve the caller's roles. User/game data never becomes instructions.
        if any(message.get('role') not in {'system', 'developer', 'user', 'assistant'}
               or not isinstance(message.get('content'), str) for message in messages):
            raise OpenAIConfigurationError('Invalid story message')
        # Application-side estimate, not the vendor tokenizer. Reserve output
        # and the complete response schema; trim only optional history/Memory.
        messages = [dict(message) for message in messages]
        def estimated_bytes():
            return len(json.dumps(schema,ensure_ascii=False).encode()) + sum(len(m['content'].encode()) for m in messages)
        limit = max(0, self.context-self.max_output_tokens)*2
        before = estimated_bytes()
        if before > limit:
            for message in messages:
                try:data=json.loads(message['content'])
                except (ValueError,TypeError):continue
                if not isinstance(data,dict) or 'latest_player_message' not in data:continue
                for field in ('history','memories'):
                    while estimated_bytes()>limit and data.get(field):
                        data[field].pop(0)
                        message['content']=json.dumps(data,ensure_ascii=False,separators=(',',':'))
            if estimated_bytes()>limit:raise StoryAIContextTooLarge('required OpenAI context exceeds application budget')
            from app.services.final_debug import event
            event('context_trim',before_bytes=before,after_bytes=estimated_bytes(),limit_bytes=limit)
        payload = dict(model=self.model, input=messages, store=False,
                       reasoning={'effort': self.reasoning_effort},
                       max_output_tokens=self.max_output_tokens,
                       text={'format': dict(type='json_schema', name='story_proposal',
                                            strict=True, schema=schema)})
        if not self._slot.acquire(blocking=False):
            raise OpenAIProviderError('busy')
        started = time.monotonic()
        outcome = 'failed'
        usage = {}
        try:
            try:
                with httpx.Client(timeout=self.timeout, trust_env=False, transport=self._transport,
                                  follow_redirects=False) as client:
                    response = client.post('https://api.openai.com/v1/responses', json=payload,
                                           headers={'Authorization': 'Bearer ' + self._key})
            except httpx.TimeoutException:
                raise OpenAIProviderError('timeout') from None
            except httpx.RequestError:
                raise OpenAIProviderError('network') from None
            if response.status_code != 200:
                try:
                    error_code = response.json().get('error', {}).get('code')
                except (ValueError, AttributeError):
                    error_code = None
                reason = {401: 'authentication', 403: 'model_access', 404: 'model_access',
                          400: 'request_schema', 422: 'request_schema', 429: 'rate_limit'}.get(
                              response.status_code, 'server' if response.status_code >= 500 else 'request_schema')
                if response.status_code == 429 and error_code in {'insufficient_quota', 'billing_hard_limit_reached'}:
                    reason = 'quota'
                raise OpenAIProviderError(reason)
            try:
                body = response.json()
                usage = body.get('usage') or {}
                if body.get('status') == 'incomplete':
                    raise OpenAIOutputError('incomplete')
                if body.get('status') != 'completed' or body.get('error'):
                    raise OpenAIOutputError('invalid_response')
                texts = []
                for item in body['output']:
                    if item.get('type') == 'reasoning':
                        continue
                    if item.get('type') != 'message' or item.get('role') != 'assistant' or item.get('status') != 'completed':
                        raise OpenAIOutputError('invalid_response')
                    for part in item['content']:
                        if part.get('type') == 'refusal':
                            raise OpenAIOutputError('refusal')
                        if part.get('type') != 'output_text':
                            raise OpenAIOutputError('invalid_response')
                        texts.append(part['text'])
                if len(texts) != 1 or len(texts[0]) > 32768:
                    raise OpenAIOutputError('invalid_response')
                parsed = json.loads(texts[0], object_pairs_hook=_unique)
                result = response_model.model_validate(parsed)
            except ValidationError:
                raise OpenAIOutputError('validation') from None
            except (ValueError, KeyError, TypeError, AttributeError):
                raise OpenAIOutputError('parsing') from None
            outcome = 'success'
            return result
        except (OpenAIProviderError, OpenAIOutputError) as error:
            outcome = error.reason
            raise
        finally:
            # Numeric usage only. No raw responses, prompt, key or headers.
            def count(value):
                return value if type(value) is int and value >= 0 else None
            safe_usage = usage if isinstance(usage, dict) else {}
            cached = safe_usage.get('input_tokens_details') or {}
            reasoning = safe_usage.get('output_tokens_details') or {}
            logger.info('openai purpose=%s model=%s result=%s calls=1 elapsed=%.3f input=%s cached=%s output=%s reasoning=%s',
                        api_purpose.get(),self.model, outcome, time.monotonic() - started,
                        count(safe_usage.get('input_tokens')),
                        count(cached.get('cached_tokens')) if isinstance(cached, dict) else None,
                        count(safe_usage.get('output_tokens')),
                        count(reasoning.get('reasoning_tokens')) if isinstance(reasoning, dict) else None)
            from app.services.final_debug import event
            event('provider_usage',purpose=api_purpose.get(),model=self.model,result=outcome,calls=1,elapsed=time.monotonic()-started,
                  input_tokens=count(safe_usage.get('input_tokens')),output_tokens=count(safe_usage.get('output_tokens')),
                  cached_tokens=count(cached.get('cached_tokens')) if isinstance(cached,dict) else None,
                  reasoning_tokens=count(reasoning.get('reasoning_tokens')) if isinstance(reasoning,dict) else None)
            self._slot.release()


def create_story_provider():
    selected = os.getenv('DUOLINK_STORY_PROVIDER', 'ollama')
    if selected == 'openai':
        return OpenAIProvider()
    if selected != 'ollama':
        raise OpenAIConfigurationError('DUOLINK_STORY_PROVIDER must be ollama or openai')
    from app.config import get_ollama_settings
    from app.services.ollama_provider import OllamaProvider
    return OllamaProvider(**get_ollama_settings())


def read_openai_key(path: Path) -> str:
    try:
        lines = [line.strip() for line in path.read_text(encoding='utf-8-sig').splitlines()
                 if line.strip() and not line.lstrip().startswith('#')]
    except (OSError, UnicodeError):
        raise ValueError('Could not read the OpenAI key file.') from None
    matches = [match[1] for line in lines if (match := re.fullmatch(r'(?:export\s+)?OPENAI_API_KEY\s*=\s*(.+)', line))]
    key = matches[0] if len(matches) == 1 else lines[0] if not matches and len(lines) == 1 else ''
    return validate_openai_key(key.strip().strip('\"\''))


def validate_openai_key(key: str) -> str:
    if not re.fullmatch(r'sk-[A-Za-z0-9_-]{12,}', key):
        raise ValueError('Set a valid server-side OPENAI_API_KEY.')
    return key
