"""Explicit opt-in additive API. Default legacy API operation set is unchanged."""
from fastapi import APIRouter, Request
from app.api.sessions import Store,Token,Scenarios
from app.schemas.final_state import FinalGameState,ProfileUpdate,ProfileResult,FinalSnapshot
from app.database.store import SessionNotFound
from app.database.final_store import update_profile
from app.services.final_suggestions import SuggestionRequest,SuggestionResult

router=APIRouter(prefix='/sessions',tags=['final story'])
suggestion_router=APIRouter(prefix='/sessions',tags=['final suggestions'])
narration_router=APIRouter(prefix='/sessions',tags=['final timeline'])
from fastapi import Query
from app.services.final_narration import TimelinePage,timeline

@narration_router.get('/{session_id}/timeline',response_model=TimelinePage)
def get_timeline(session_id:str,store:Store,token:Token,limit:int=Query(default=60,ge=1,le=100),before:int|None=Query(default=None,ge=0)):
    return timeline(store,session_id,token,limit,before)

@router.get('/{session_id}/final',response_model=FinalSnapshot)
def get_final(session_id:str,store:Store,token:Token,scenarios:Scenarios):
    state=store.get_state(session_id,token);bundle=scenarios.for_state(state)
    if not isinstance(state,FinalGameState): raise SessionNotFound(session_id)
    from app.services.final_scene import final_snapshot
    return final_snapshot(state,bundle)

@router.post('/{session_id}/profile',response_model=ProfileResult)
def set_profile(session_id:str,body:ProfileUpdate,store:Store,token:Token,scenarios:Scenarios):
    state=store.get_state(session_id,token);scenarios.for_state(state)
    return update_profile(store,session_id,token,body)


@suggestion_router.post('/{session_id}/suggestions',response_model=SuggestionResult)
def suggest(session_id:str,body:SuggestionRequest,store:Store,token:Token,scenarios:Scenarios,request:Request):
    from app.services.story_turn import StoryTurnProcessor
    from app.services.ollama_provider import StoryAIUnavailable
    processor=request.app.state.story_processor
    if not isinstance(processor,StoryTurnProcessor):raise StoryAIUnavailable('story provider required')
    return request.app.state.final_suggestions.get(store,scenarios,processor.provider,session_id,token,body)
