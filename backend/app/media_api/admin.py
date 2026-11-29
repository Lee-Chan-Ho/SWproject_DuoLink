"""Read-only administrator catalog; capabilities are checked by the server boundary."""
from app.image_manager.repository import RepositoryError


class AdminQueries:
    def __init__(self,repository):self.repository=repository

    def list(self,*,purpose=None,quality=None,lifecycle=None,query='',after='',limit=30):
        if not 1<=limit<=100 or len(query)>200:raise RepositoryError('INVALID_SEARCH',422)
        filters={'purpose':(purpose,{'BACKGROUND','CHARACTER','CHARACTER_VARIANT','EVENT','POSTPROCESS','CG','FULL_CG'}),
            'quality_status':(quality,{'REVIEW_PENDING','ACCEPTED','REJECTED','UNAPPROVED'}),'lifecycle':(lifecycle,{'ACTIVE','BLOCKED','DELETED','DELETE_PENDING'})}
        clauses=['a.asset_id>?'];parameters=[after]
        for field,(value,allowed) in filters.items():
            if value is not None:
                if value not in allowed:raise RepositoryError('INVALID_SEARCH',422)
                if field=='quality_status' and value=='UNAPPROVED':
                    clauses.append("a.quality_status IN ('REVIEW_PENDING','REJECTED')");continue
                clauses.append('a.'+field+'=?');parameters.append(value)
        if query:
            clauses.append("(instr(lower(a.asset_id),lower(?))>0 OR instr(lower(COALESCE(i.context_id,'')),lower(?))>0 OR instr(lower(a.style_id),lower(?))>0)")
            parameters.extend([query,query,query])
        with self.repository.connection() as con:
            rows=con.execute('''SELECT a.asset_id,a.version,a.purpose,a.width,a.height,a.style_id,a.quality_status,a.lifecycle,
                a.visibility,a.share_approved,s.status AS owner_status,i.context_id
                FROM media_assets a JOIN scopes s ON s.scope_id=a.owner_scope LEFT JOIN generation_intents i ON i.job_id=a.job_id
                WHERE '''+' AND '.join(clauses)+' ORDER BY a.asset_id LIMIT ?',[*parameters,limit+1]).fetchall()
        return {'assets':[dict(row) for row in rows[:limit]],'next_after':rows[limit-1]['asset_id'] if len(rows)>limit else None}

    def audit(self,*,after=0,limit=30):
        if after<0 or not 1<=limit<=100:raise RepositoryError('INVALID_PAGE_LIMIT',422)
        with self.repository.connection() as con:
            rows=con.execute('SELECT access_id,asset_id,asset_version,actor_id,created_at FROM review_access_audit WHERE access_id>? ORDER BY access_id LIMIT ?',(after,limit+1)).fetchall()
        return {'events':[dict(row) for row in rows[:limit]],'next_after':rows[limit-1]['access_id'] if len(rows)>limit else None}
