"""Server-side OpenAI transport for the existing story proposal contract."""
import json
import re
from pathlib import Path
from threading import BoundedSemaphore

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas.story_ai import StoryAIResponse
from app.services.ollama_provider import StoryAIContextTooLarge, StoryAIInvalidResponse, StoryAIUnavailable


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


def strict_schema(model: type[BaseModel]) -> dict:
    # All properties are present in a strict response. Optional values remain nullable.
    schema = model.model_json_schema()

    def visit(node):
        if isinstance(node, list):
            for child in node:
                visit(child)
        elif isinstance(node, dict):
            if node.get('type') == 'object' and 'properties' in node:
                node['required'] = list(node['properties'])
                node['additionalProperties'] = False
            for key in ('default', 'minLength', 'maxLength'):
                node.pop(key, None)
            for child in node.values():
                visit(child)

    visit(schema)
    return schema


class OpenAIStoryProvider:
    allow_dialogue_repair = True

    def __init__(self, api_key: str, *, model='gpt-4.1-mini', timeout=18.0, transport=None):
        self._key = validate_openai_key(api_key)
        if not model or not 1 <= timeout <= 60:
            raise ValueError('Invalid OpenAI story settings')
        self.model = model
        self.timeout = timeout
        self.context = 4096  # Story prompt budget, independent of the provider's context window.
        self._transport = transport
        self._slot = BoundedSemaphore(2)

    def generate(self, messages: list[dict[str, str]], response_model=StoryAIResponse):
        payload = {'model': self.model, 'input': messages, 'store': False, 'max_output_tokens': 512,
                   'text': {'format': {'type': 'json_schema', 'name': response_model.__name__, 'strict': True,
                                       'schema': strict_schema(response_model)}}}
        if not self._slot.acquire(blocking=False):
            raise StoryAIUnavailable('OpenAI story request capacity reached')
        try:
            with httpx.Client(base_url='https://api.openai.com/v1/', timeout=self.timeout, trust_env=False,
                              transport=self._transport, headers={'Authorization': 'Bearer ' + self._key}) as client:
                response = client.post('responses', json=payload)
                response.raise_for_status()
            return self._parse(response.json(), response_model)
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 400:
                try:
                    code = error.response.json()['error']['code']
                except (KeyError, TypeError, ValueError):
                    code = None
                if code == 'context_length_exceeded':
                    raise StoryAIContextTooLarge('OpenAI story context too large') from None
            raise StoryAIUnavailable(f'OpenAI story request failed (HTTP {error.response.status_code})') from None
        except httpx.RequestError:
            raise StoryAIUnavailable('OpenAI story connection failed') from None
        except (ValueError, KeyError, TypeError, ValidationError):
            raise StoryAIInvalidResponse('Invalid OpenAI story response') from None
        finally:
            self._slot.release()

    @staticmethod
    def _parse(body, response_model):
        if body['status'] != 'completed':
            raise ValueError('incomplete response')
        chunks = [part for item in body['output'] if item['type'] == 'message' and item['role'] == 'assistant'
                  for part in item['content']]
        if len(chunks) != 1 or chunks[0]['type'] != 'output_text' or len(chunks[0]['text']) > 8192:
            raise ValueError('invalid output')

        def no_duplicates(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError('duplicate JSON field')
            return result

        return response_model.model_validate(json.loads(chunks[0]['text'], object_pairs_hook=no_duplicates))
