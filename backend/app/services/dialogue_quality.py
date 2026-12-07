"""Conservative presentation layer. Never modifies consent, actions or game state."""
import re
from difflib import SequenceMatcher


def speech_style(bundle, state):
    char = next(c for c in bundle.characters if c.character_id == state.scene.character_id)
    return char.speech_style[state.relationships[char.character_id].status]


def casual_style(style):
    return '반말' in style


def adjust_style(reply, style, player_name=None):
    """Limited suffix and fixed-phrase normalization, not a general Korean translator."""
    if not casual_style(style):
        if '해요체' in style:
            return {'알겠어. 우리 여기까지 하자.': '알겠어요. 우리 여기까지 해요.',
                    '응, 좋아. 앞으로도 함께하자.': '네, 좋아요. 앞으로도 함께해요.'}.get(reply, reply)
        return reply
    replacements = {
        '저도 좋아해요. 우리 사귀어요.': '나도 너 좋아해. 우리 사귀자.',
        '좋아요.': '좋아.',
        '같이 가요.': '같이 가자.', '같이 갈까요?': '같이 갈까?',
        '도착했어요.': '도착했어.', '알겠어요.': '알겠어.', '다음에 가요.': '다음에 가자.',
        '저도 좋아해요.': '나도 좋아해.', '우리 사귀어요.': '우리 사귀자.',
        '같이 가자는 약속부터 정하면 좋겠어요.': '같이 갈 약속부터 정하자.',
        '지금은 거기로 같이 갈 수 없어요.': '지금은 거기로 같이 갈 수 없어.',
        '갑자기 무슨 소리예요? 다른 이야기를 해요.': '갑자기 무슨 소리야? 다른 얘기 하자.',
        '마음은 고마워요. 아직은 조금 더 알아가고 싶어요.': '마음은 고마워. 아직은 조금 더 알아가고 싶어.',
        '그래요. 그동안 고마웠어요.': '그래. 그동안 고마웠어.',
        '그 이야기는 조금 더 나눠 봐요.': '그 얘기는 조금 더 나눠 보자.',
        '아직 그렇게 하기는 어려워요. 조금 더 이야기해요.': '아직은 어려워. 조금 더 이야기하자.',
        '음, 조금 더 생각해 볼게요.': '음, 조금 더 생각해 볼게.',
        '미안해요, 지금은 여기서 조금 더 이야기하고 싶어요.': '미안, 지금은 여기서 조금 더 이야기하고 싶어.',
        '잠깐만요. 아직 출발하기는 어려워요.': '잠깐만. 아직 출발하기는 어려워.',
        '이미 정한 약속부터 이야기해요.': '이미 정한 약속부터 이야기하자.',
        '그렇게 말하면 저도 속상해요.': '그렇게 말하면 나도 속상해.',
    }
    # Match longer complete phrases first; do not rewrite quoted text or player facts.
    for old, new in sorted(replacements.items(), key=lambda item: -len(item[0])):
        if reply == old:
            return new
    if re.fullmatch(r'좋아요\. [가-힣 ]+에 같이 가요\.', reply):
        return reply.replace('좋아요.', '좋아.', 1).removesuffix('가요.') + '가자.'
    # Protect quoted titles/facts, but normalize the surrounding sentence.
    parts = quoted_parts(reply)
    if len(parts) > 1:
        return ''.join(part if i % 2 else adjust_style(part, style, player_name) for i, part in enumerate(parts))
    if player_name:
        reply = re.sub(r'(?<![가-힣])'+re.escape(player_name)+r'(?:\s*님|\s+씨)(?=\s|[,.!?은는이가과와을를]|$)', player_name, reply)
        # Only an isolated vocative before thanks; retain names and particles in
        # ordinary sentences (e.g. "민준이도", "민준이랑") and quoted titles.
        if re.fullmatch(r'[가-힣]+', player_name):
            vocative = player_name + ('아' if (ord(player_name[-1])-0xAC00) % 28 else '야')
            reply = re.sub(r'(?<![가-힣])'+re.escape(player_name)+r'이\s+(?=고마워|고맙)', vocative+', ', reply)
    reply = re.sub(r'(?<![가-힣])저도(?=\s)', '나도', reply)
    reply = re.sub(r'(?<![가-힣])저는(?=\s)', '나는', reply)
    reply = re.sub(r'(?<![가-힣])네,\s*', '응, ', reply)
    endings = {'즐거웠습니다':'즐거웠어', '기쁩니다':'기뻐', '합니다':'해',
               '해요':'해', '했어요':'했어', '였어요':'였어', '있어요':'있어', '없어요':'없어',
               '좋아요':'좋아', '고마워요':'고마워', '반가워요':'반가워', '싶어요':'싶어',
               '갈까요':'갈까', '네요':'네', '군요':'구나', '죠':'지', '게요':'게',
               '재미있어요':'재미있어', '읽어볼래요':'읽어볼래', '아니요':'아니', '바랄게요':'바랄게', '좋겠어요':'좋겠어', '맞아요':'맞아', '잖아요':'잖아', '모르겠어요':'모르겠어', '됐어요':'됐어'}
    reply = re.sub(r'(?<![가-힣])아니요(?=,)', '아니', reply)
    reply = reply.replace('시험도 잘 보시길', '시험도 잘 보길')
    # No generic '습니다' -> '어': stem conjugation is not that simple.
    pattern = '|'.join(map(re.escape, sorted(endings, key=len, reverse=True)))
    return re.sub(r'('+pattern+r')(?=[.!?。？！]|$)', lambda m: endings[m.group()], reply)


def repeats_recent(reply, history):
    def norm(t): return re.sub(r'[^가-힣A-Za-z0-9]', '', ' '.join(quoted_parts(t)[::2])).lower()
    key = norm(reply)
    # Avoid regenerating brief, ordinary acknowledgements and canned decisions.
    if len(key) < 14:
        return False
    for message in history[-6:]:
        if message.speaker != 'CHARACTER':
            continue
        previous = norm(message.content)
        if previous == key:
            return True
        # Long, substantially shared wording only. This is lexical similarity,
        # not semantic equivalence; brief greetings/acknowledgements stay valid.
        if min(len(key), len(previous)) >= 24:
            match = SequenceMatcher(None, key, previous, autojunk=False)
            shared = match.find_longest_match().size
            if shared >= 20 and shared >= .6 * min(len(key), len(previous)):
                return True
            if match.ratio() >= .85:
                return True
    return False


def quoted_parts(reply):
    """Alternating unquoted/quoted segments; unmatched quotes are not rewritten."""
    return re.split(r"(\"[^\"]*\"|“[^”]*”|'[^']*'|‘[^’]*’)", reply)


def speaker_issue(reply, character_name, player_name=None):
    """Detect a few high-confidence self/other confusions, not all grammar."""
    plain = ' '.join(quoted_parts(reply)[::2])
    if re.search(r'(?:하루가|오늘이)\s*즐겁게\s*지내', plain):
        return 'malformed_wish'
    if re.search(r'(?:저는|나는)\s*'+re.escape(character_name)+r'이라니', plain):
        return 'malformed_self_intro'
    names = {character_name}
    if re.fullmatch(r'[가-힣]{3}', character_name):
        names.add(character_name[1:])
    for name in names - {player_name}:
        if re.search(r'(?<![가-힣])'+re.escape(name)+r'(?:이랑|랑|와|과|하고)\s*(?:이렇게\s*)?(?:대화|이야기|함께|같이)', plain):
            return 'self_as_partner'
        if re.search(r'(?<![가-힣])'+re.escape(name)+r'(?:님|\s*씨)(?:[,!]|\s)', plain):
            return 'self_as_partner'
    return None


def style_issue(reply, style):
    plain = ' '.join(quoted_parts(reply)[::2])
    if casual_style(style):
        if re.search(r'(?:요|습니다|습니까|세요)(?=[.!?。？！]|$)', plain) or re.search(r'보시길|하셨|계신가', plain):
            return 'polite_in_casual'
    elif '해요체' in style and re.search(r'(?:고마워|반가워|좋아|재미있어|알겠어|갈까|가자|맞지|그렇지|했어|좋겠어|말해)(?=[.!?。？！]|$)', plain):
        return 'casual_in_polite'
    return None


def appointment_issue(reply, history, memories, latest=''):
    """Narrow guard for reusing an exam time as an already agreed meeting.

    Only matching explicit day/clock times and declarative meeting promises are
    checked. New offers remain valid; model claims alone are not agreement.
    This is not a general appointment or Korean semantic parser.
    """
    from app.services.memory import normalized_value, extract_memories
    hours = {word: str(i) for i, word in enumerate(
        ('한','두','세','네','다섯','여섯','일곱','여덟','아홉','열','열한','열두'), 1)}
    def clocks(text):
        return {(day, period, str(int(hours.get(hour, hour))), str(int(minute or '0')))
                for day, period, hour, minute in re.findall(
                    r'(?:(오늘|내일|모레)\s*)?(오전|오후)\s*(\d{1,2}|열두|열한|열|아홉|여덟|일곱|여섯|다섯|네|세|두|한)\s*시(?:\s*(\d{1,2})\s*분)?', text)}
    exam_times = set()
    for memory in [*memories, *extract_memories(latest)]:
        if memory.fact_type == 'exam_time':
            exam_times.update(clocks(normalized_value(memory) or ''))
    if not exam_times:
        return None
    meeting = r'(?<![가-힣])(?:만날게(?:요)?|만나요|만나자|또\s*볼게(?:요)?|뵐게요|(?:또|우리|같이)\s*(?:봐요|봐|보자))(?=[.!?。？！\s]|$)'
    def player_meeting(text, times):
        return (bool(clocks(text) & times) and bool(re.search(r'만나|보자|볼까|볼래', text))
                and not re.search(r'(?:안|못)\s*(?:만|볼|보)|않|말자|만약|가정|면(?:\s|,)|["“‘\']', text))
    plain = ' '.join(quoted_parts(reply)[::2])
    for sentence in re.split(r'(?<=[.!?。？！])\s*', plain):
        times = clocks(sentence) & exam_times
        if not times or not re.search(meeting, sentence):
            continue
        if re.search(r'[?？]|까요|할래|어때|괜찮|혹시|시간\s*(?:되면|되실)|면\s|(?:안|못)\s*만나|만나지\s*않', sentence):
            continue
        if player_meeting(latest, times):
            continue
        agreed = False
        recent = list(history[-12:])
        for i, message in enumerate(recent):
            if message.speaker == 'PLAYER' and player_meeting(message.content, times):
                if i+1 < len(recent) and recent[i+1].speaker == 'CHARACTER' and re.match(r'(?:응|네|좋아|좋습니다|그래|알겠)', recent[i+1].content):
                    agreed = True
            if message.speaker == 'CHARACTER' and clocks(message.content) & times and re.search(r'만날까|볼까|만날래|볼래', message.content):
                response = recent[i+1].content if i+1 < len(recent) and recent[i+1].speaker == 'PLAYER' else latest if i == len(recent)-1 else ''
                if re.fullmatch(r'(?:응|네|좋아(?:요)?|그래(?:요)?)(?:[, ]+(?:그때\s*)?(?:만나자|만나요|보자))?[.! ]*', response):
                    agreed = True
        if not agreed:
            return 'unagreed_exam_meeting'
    return None
