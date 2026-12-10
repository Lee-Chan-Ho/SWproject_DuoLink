"""Development-only turn processor. Does NOT implement Story AI or Game Director."""
from app.schemas.common import TurnRequest
from app.schemas.game import ChatMessage, GameState


class MockTurnProcessor:
    def process(self, state: GameState, request: TurnRequest) -> tuple[GameState, ChatMessage]:
        # No movement, event, relationship or emotion changes are permitted yet.
        # Never interpret free text as a command or mutate the input state.
        text = request.message.casefold()
        if any(word in text for word in ('안녕', '반가워', 'hello')):
            reply = '안녕! 반가워. 오늘은 어떤 이야기를 해 볼까?'
        else:
            reply = '그렇구나. 조금 더 이야기해 줄래?'
        approved = GameState.model_validate(state.model_dump() | {
            'state_version': state.state_version + 1,
        })
        return approved, ChatMessage(speaker='CHARACTER',
                                     character_id=state.scene.character_id,
                                     content=reply)
