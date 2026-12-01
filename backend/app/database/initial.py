"""Legacy stage 2/3 test fixture; live sessions use ScenarioRegistry."""
from app.schemas.game import GameState, Relationship, Scene, Story


def test_world_initial_state() -> GameState:
    return GameState(session_id='template', world_id='test_world',
                     scene=Scene(location_id='location_01', character_id='character_01'),
                     story=Story(active_event_id='event_01', event_status={'event_01': 'ACTIVE'}),
                     relationships={'character_01': Relationship()})
