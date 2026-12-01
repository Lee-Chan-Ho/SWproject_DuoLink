"""Profile settings use the same auth, version lock and SQLite transaction."""
from app.schemas.final_state import FinalGameState,ProfileResult
from app.schemas.state_codec import restore_state


def update_profile(store,session_id,token,request):
    from app.database.store import RequestConflict,StateConflict,SessionEnded,SessionNotFound,utc_now
    with store.write() as db:
        row=store._authorized(db,session_id,token)
        state=restore_state(row['state_json'])
        if not isinstance(state,FinalGameState): raise SessionNotFound(session_id)
        db.execute('CREATE TABLE IF NOT EXISTS final_profile_requests (session_id TEXT NOT NULL REFERENCES game_sessions(session_id), request_id TEXT NOT NULL, request_json TEXT NOT NULL, result_json TEXT NOT NULL, PRIMARY KEY(session_id,request_id))')
        old=db.execute('SELECT request_json,result_json FROM final_profile_requests WHERE session_id=? AND request_id=?',(session_id,request.request_id)).fetchone()
        if old:
            if old['request_json']!=request.model_dump_json(): raise RequestConflict()
            return ProfileResult.model_validate_json(old['result_json'])
        if state.state_version!=request.expected_state_version: raise StateConflict()
        if state.story.ending_id: raise SessionEnded()
        state.final_story.profile=request.profile.model_copy(deep=True)
        state.state_version+=1
        # Settings do not disclose information to the character or create chat.
        result=ProfileResult(state_version=state.state_version,profile=state.final_story.profile)
        db.execute('UPDATE game_sessions SET state_json=?,state_version=?,updated_at=? WHERE session_id=? AND state_version=?',(state.model_dump_json(),state.state_version,utc_now(),session_id,request.expected_state_version))
        db.execute('INSERT INTO final_profile_requests VALUES (?,?,?,?)',(session_id,request.request_id,request.model_dump_json(),result.model_dump_json()))
        return result
