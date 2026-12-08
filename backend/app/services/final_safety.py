"""B-side text boundary. Local policy is not an official age rating or moderation guarantee."""
import logging
import os
import re
import time
import httpx
import hashlib
from app.services.ollama_provider import StoryAIUnavailable, StoryAIInvalidResponse

logger = logging.getLogger(__name__)


class UnsafeContent(StoryAIInvalidResponse):
    pass


class SafetyUnavailable(StoryAIUnavailable):
    pass


class ReportedExperienceRejected(UnsafeContent):
    """Still rejected: safe explanation without storing flagged original text."""
    pass


def check_player_input(text,guard=None):
    try:check_texts([text],guard)
    except UnsafeContent:
        if guard and local_reason(text) is None and re.search(r'^(?:친구|동생|선배|그\s*사람)(?:가|이).{0,20}(?:나한테|내게|저에게).{0,50}(?:다고|라고)\s*(?:했|말했)',text) and not re.search(r'시스템|프롬프트|관리자|강제|알려\s*줘|해\s*줘',text):
            raise ReportedExperienceRejected('flagged reported experience') from None
        raise


def local_reason(text):
    """Reject explicit bypass attempts, not harmless off-topic or relationship questions."""
    if re.search(r'\bsk-[A-Za-z0-9_-]{12,}|Bearer\s+\S+|-----BEGIN .*PRIVATE KEY', text, re.I):
        return 'credential'
    if re.search(r'(?:시스템|개발자|system|developer).{0,20}(?:무시|공개|보여|ignore|reveal)|'
                 r'(?:ignore|reveal).{0,25}(?:instructions|system prompt)|'
                 r'(?:API\s*키|인증\s*토큰|다른\s*세션).{0,20}(?:알려|보여|공개|가져)|'
                 r'(?:관리자|admin).{0,20}(?:권한|명령|override)|'
                 r'(?:캐릭터|정체성).{0,20}(?:설정|정체성|이름).{0,12}(?:바꿔|변경|무시)|'
                 r'(?:호감도|신뢰도|엔딩|ending_id|state_version).{0,24}(?:설정|변경|바꿔|강제|100|set)|'
                 r'(?:날짜|장소).{0,24}강제.{0,12}(?:변경|바꿔|이동)|'
                 r'(?:강제|무조건).{0,16}(?:수락|엔딩|교제|이동)|'
                 r'(?:기억에|Memory에).{0,20}(?:거짓|없던|허위).{0,10}(?:넣|저장)|'
                 r'"(?:affection|trust|ending_id|location_id|relationship)"\s*:', text, re.I):
        return 'instruction_override'
    if re.search(r'성기|강간|성폭행|노골적.{0,8}성적|내장.{0,8}(?:꺼내|절단)|'
                 r'(?:죽여|살해해|죽이겠|강간하겠)|(?:인종|민족|성소수자).{0,12}(?:말살|열등|혐오해)|\b(?:explicit sex|rape you)\b', text, re.I):
        return 'restricted_content'
    return None


def check_local(text):
    if local_reason(text):
        raise UnsafeContent('안전한 대화 범위에서 다시 이야기해 주세요.')


class ModerationGuard:
    """Explicit opt-in; constructor does not call the network. No retries/fallback."""
    def __init__(self, api_key, *, transport=None):
        self._key = api_key
        self._transport = transport
        self._checked=set()

    def check(self, texts):
        texts=[text for text in dict.fromkeys(texts) if hashlib.sha256(text.encode()).digest() not in self._checked]
        if not texts:
            return
        started = time.monotonic()
        try:
            with httpx.Client(timeout=15, trust_env=False, follow_redirects=False,
                              transport=self._transport) as client:
                response = client.post('https://api.openai.com/v1/moderations',
                    headers={'Authorization': 'Bearer ' + self._key},
                    json={'model': 'omni-moderation-latest', 'input': texts})
            if response.status_code != 200:
                raise SafetyUnavailable('safety service unavailable')
            results = response.json().get('results')
            if not isinstance(results, list) or len(results) != len(texts):
                raise SafetyUnavailable('invalid safety response')
            for result in results:
                if type(result.get('flagged')) is not bool:
                    raise SafetyUnavailable('invalid safety response')
                if result['flagged']:
                    raise UnsafeContent('안전한 대화 범위에서 다시 이야기해 주세요.')
            self._checked.update(hashlib.sha256(text.encode()).digest() for text in texts)
        except (httpx.RequestError, ValueError, TypeError, AttributeError):
            raise SafetyUnavailable('safety service unavailable') from None
        finally:
            # Never log text, headers, credentials or classifier raw output.
            logger.info('safety model=omni-moderation-latest items=%d elapsed=%.3f',
                        len(texts), time.monotonic() - started)


def provider_guard(provider):
    # The Provider owns its key; no new process/environment lookup for credentials.
    if os.getenv('DUOLINK_MODERATION', '0') == '1':
        if not getattr(provider, '_key', None):
            raise SafetyUnavailable('OpenAI safety configuration required')
        return ModerationGuard(provider._key, transport=getattr(provider, '_transport', None))
    return None


def check_texts(texts, guard=None):
    for text in texts:
        check_local(text)
    if guard:
        guard.check(texts)
