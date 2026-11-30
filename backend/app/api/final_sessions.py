"""Explicit opt-in additive API. Default legacy API operation set is unchanged."""
from fastapi import APIRouter
from app.api.sessions import Store,Token,Scenarios
from app.schemas.final_state import FinalGameState,ProfileUpdate,ProfileResult,FinalSnapshot
from app.database.store import SessionNotFound
from app.database.final_store import update_profile

router=APIRouter(prefix='/sessions',tags=['final story'])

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
