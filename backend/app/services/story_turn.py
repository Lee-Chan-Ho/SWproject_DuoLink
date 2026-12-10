"""Generate dialogue and memory candidates, without granting the AI state authority."""
from app.schemas.game import ChatMessage, GameState
from app.services.memory import extract_memories
from app.services.prompt_builder import build_messages


class StoryTurnProcessor:
    def __init__(self, provider):
        self.provider = provider

    def process(self, state, request, bundle, history, memories):
        prompt = build_messages(bundle, state, request.message, history, memories, self.provider.context)
        proposal = self.provider.generate(prompt)
        # Director is not implemented yet. Do not apply emotion, movement, intent or relationship proposals.
        approved = GameState.model_validate(state.model_dump() | {'state_version': state.state_version + 1})
        reply = ChatMessage(speaker='CHARACTER', character_id=state.scene.character_id, content=proposal.reply)
        return approved, reply, extract_memories(request.message)
