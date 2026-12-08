"""Local Ollama JSON-schema transport. No implicit Mock fallback."""
from threading import BoundedSemaphore
import json
import httpx
from pydantic import ValidationError
from app.schemas.story_ai import StoryAIResponse


class StoryAIUnavailable(Exception):
    pass


class StoryAIInvalidResponse(Exception):
    pass


class StoryAIContextTooLarge(Exception):
    pass


class OllamaProvider:
    def __init__(self, model='qwen3.5:9b', context=4096, timeout=60.0, transport=None, keep_alive: str | int = '15m'):
        self.model = model
        self.context = context
        self.timeout = timeout
        self.transport = transport  # injectable for tests only
        self.keep_alive = keep_alive
        self._slot = BoundedSemaphore(1)

    def generate(self, messages: list[dict[str, str]], response_model=StoryAIResponse) -> StoryAIResponse:
        payload = {'model': self.model, 'messages': messages, 'stream': False,
                   'think': False, 'format': response_model.model_json_schema(),
                   'keep_alive': self.keep_alive, 'options': {'num_ctx': self.context, 'num_predict': 256,
                                                    'temperature': 0.2, 'seed': 42}}
        if not self._slot.acquire(blocking=False):
            raise StoryAIUnavailable('local model busy')
        try:
            try:
                with httpx.Client(base_url='http://127.0.0.1:11434', timeout=self.timeout,
                                  trust_env=False, transport=self.transport) as client:
                    response = client.post('/api/chat', json=payload)
                    response.raise_for_status()
            except httpx.HTTPError as exc:
                raise StoryAIUnavailable('Ollama request failed') from exc
            try:
                body = response.json()
                if not isinstance(body, dict) or body.get('done') is not True or body.get('done_reason') != 'stop':
                    raise ValueError('incomplete generation')
                msg = body['message']
                if not isinstance(msg, dict) or msg.get('thinking') or msg.get('tool_calls'):
                    raise ValueError('unexpected model output')
                content = msg['content']
                if not isinstance(content, str) or len(content) > 8192:
                    raise ValueError('invalid content')
                def no_duplicates(pairs):
                    result = {}
                    for k, v in pairs:
                        if k in result:
                            raise ValueError('duplicate field')
                        result[k] = v
                    return result
                return response_model.model_validate(json.loads(content, object_pairs_hook=no_duplicates))
            except (ValueError, KeyError, TypeError, ValidationError) as exc:
                raise StoryAIInvalidResponse('invalid structured output') from exc
        finally:
            self._slot.release()
