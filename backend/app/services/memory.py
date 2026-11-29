"""Conservative memory extraction: store explicit player statements verbatim.

Not a general semantic memory extractor. Questions, speculation and instructions
are not intentionally supported. All stored content is untrusted dialogue data.
"""
import re
from app.schemas.story_ai import MemoryFact

_PATTERNS = {
    'player_name': r'(?:제|내)\s*이름은\s*[가-힣A-Za-z]{1,20}(?:이에요|예요|입니다|이야|야|이라고\s*해요|라고\s*해요)',
    'favorite_food': r'(?:제가|내가)?\s*좋아하는\s*음식은\s*[가-힣A-Za-z0-9 ]{1,35}(?:이에요|예요|입니다|이야|야)',
    'likes': r'(?:제가|저는|나는|난)\s*[가-힣A-Za-z0-9 ]{1,35}(?:을|를)\s*좋아(?:해요|합니다|해)',
    'preference': r'(?:제|내)\s*취미는\s*[가-힣A-Za-z0-9 ]{1,35}(?:이에요|예요|입니다|이야|야)',
    'exam_time': r'(?:오늘|내일|모레)?\s*(?:제|내)?\s*시험은\s*(?:오전|오후|아침|저녁)\s*(?:[0-9]{1,2}|[한두세네다섯여섯일곱여덟아홉열]+)\s*시(?:\s*[0-9]{1,2}\s*분)?(?:이에요|예요|입니다|이야|야)',
}


def extract_memories(message: str) -> list[MemoryFact]:
    facts = []
    # Full sentence match reduces accidental extraction from quoted or hypothetical text.
    # A question, quoted example or condition is deliberately ignored as a whole.
    if any(mark in message for mark in ('?', '？', '"', '“', '”', '\u2019', "'", '만약', '가정', '예를 들어')):
        return facts
    for match in re.finditer(r'[^.!?\n]+(?:[.!]|$)', message):
        sentence = match.group().strip().rstrip('.!').strip()
        for kind, pattern in _PATTERNS.items():
            if re.fullmatch(pattern, sentence) and len(sentence) <= 160:
                fact = MemoryFact(fact_type=kind, content=sentence)
                if fact not in facts:
                    facts.append(fact)
                break
        if len(facts) >= 4:
            break
    return facts


def normalized_value(fact):
    """Derive the value from the exact stored statement; never trust a model extraction."""
    text = fact.content
    if not re.fullmatch(_PATTERNS[fact.fact_type], text):
        return None
    if fact.fact_type == 'likes':
        return re.sub(r'(?:을|를)\s*좋아(?:해요|합니다|해)$', '', re.sub(r'^(?:제가|저는|나는|난)\s*', '', text)).strip()
    prefixes = {'player_name': r'^(?:제|내)\s*이름은\s*',
                'favorite_food': r'^(?:제가|내가)?\s*좋아하는\s*음식은\s*',
                'preference': r'^(?:제|내)\s*취미는\s*',
                'exam_time': r'^(?:(오늘|내일|모레)\s*)?(?:제|내)?\s*시험은\s*'}
    if fact.fact_type == 'exam_time':
        match = re.match(prefixes[fact.fact_type], text)
        day = match.group(1) or ''
        text = ((day + ' ') if day else '') + text[match.end():]
    else:
        text = re.sub(prefixes[fact.fact_type], '', text)
    return re.sub(r'(?:이라고\s*해요|라고\s*해요|이에요|예요|입니다|이야|야)$', '', text).strip()
