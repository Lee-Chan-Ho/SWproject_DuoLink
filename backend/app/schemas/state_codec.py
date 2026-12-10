"""Read legacy JSON unchanged; only final-scenario JSON gets the extension."""
import json
from app.schemas.game import GameState

def restore_state(value):
    data=json.loads(value) if isinstance(value,str) else value
    if data.get('world_id')=='duolink_final':
        from app.schemas.final_state import FinalGameState
        return FinalGameState.model_validate(data)
    return GameState.model_validate(data)
