"""Prepare a blinded manual diary. Never starts servers or makes model/API calls."""
import argparse,json,re
from pathlib import Path

BRIEF='''# 공략 없는 자유 플레이

일반 게임 화면, 현재 캐릭터 대사/상황, 공개된 이전 대화만 사용합니다.
내부 사건ID·완료 조건·점수·기존 성공 스크립트는 보지 않습니다.
추천은 선택 사항입니다. 거절하거나 일상 대화를 즐겨도 괜찮습니다.
같은 진행 의사를 두세 번 표현해도 응답이 달라지지 않으면 기록하고 중단합니다.
실제 게임 시작과 API 비용은 별도 승인 뒤 사용자가 수행합니다.
이 도구는 게임/Mock 모드가 아니며 서버·브라우저·모델을 실행하지 않습니다.
API 키·인증 정보는 입력하지 않습니다. 기록은 비공개로 보관합니다.
'''

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--record',action='store_true')
    a=p.parse_args();root=a.output.resolve();source=Path(__file__).resolve().parents[2]
    if root==source or source.is_relative_to(root):p.error('Choose a separate new diary directory')
    if root.is_relative_to(source) and not root.is_relative_to(source/'.local'):p.error('Private diaries inside source must use .local')
    try:root.mkdir(parents=True,exist_ok=False)
    except FileExistsError:p.error('Output exists; preserve it and choose a new path')
    (root/'PLAYER_BRIEF.md').write_text(BRIEF,encoding='utf-8')
    (root/'visible-turns.jsonl').touch()
    if not a.record:print('Prepared only; no API/server/browser/model call.');return
    print('Enter only visible UI data. Empty player input stops the diary.')
    with (root/'visible-turns.jsonl').open('a',encoding='utf-8') as f:
        n=0
        while True:
            text=input('Player input: ').strip()
            if not text:break
            reply=input('Displayed character reply: ');scene=input('Visible chapter/date/location/situation: ')
            value=dict(turn=n+1,player=text,character=reply,visible_scene=scene)
            material=json.dumps(value,ensure_ascii=False)
            if re.search(r'sk-(?:proj-)?[A-Za-z0-9_-]{12,}|Bearer\s+\S+|api[_ -]?key|event_\d|project_solution|state_version|호감도\s*\d|신뢰도\s*\d',material,re.I):
                print('Credential/internal information rejected; nothing saved.');continue
            n+=1;f.write(material+'\n');f.flush()

if __name__=='__main__':main()
