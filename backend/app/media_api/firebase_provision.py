"""Explicit operator provisioning. No passwords, no automatic signup/admin assignment."""
import hashlib
from firebase_admin import auth,firestore
from google.cloud.firestore_v1 import transactional
from app.image_manager.repository import RepositoryError
from app.media_api.firebase_accounts import FirebaseAccountBinding


def provision(gateway,uid,role,*,apply=False):
    user=auth.get_user(uid,app=gateway.app)
    if user.disabled:raise RepositoryError('ACCOUNT_DISABLED',403)
    scope_id='scope_fb_'+hashlib.sha256(uid.encode()).hexdigest()[:32]
    binding_ref=gateway.db.collection('accountBindings').document(uid)
    previous=binding_ref.get(timeout=10,retry=None)
    if previous.exists:
        old=FirebaseAccountBinding.model_validate(previous.to_dict())
        if old.uid!=uid or old.status!='ACTIVE':raise RepositoryError('EXISTING_BINDING_REQUIRES_MANUAL_RECONCILIATION',409)
        scope_id=old.owner_scope_id
    else:old=None
    value=FirebaseAccountBinding(uid=uid,role=role,status='ACTIVE',owner_scope_id=scope_id,
        owner_epoch=old.owner_epoch if old else 1,auth_epoch=old.auth_epoch+(old.role!=role) if old else 0,
        version=old.version+(old.role!=role) if old else 1)
    if not apply:return {'uid':uid,'role':role,'owner_scope_id':scope_id,'status':'DRY_RUN','remote_writes':0}
    with gateway.repository.connection() as con:
        local=con.execute('SELECT * FROM scopes WHERE scope_id=?',(scope_id,)).fetchone()
        if local and (local['status']!='ACTIVE' or local['principal_id']!=uid or local['lifecycle_epoch']!=value.owner_epoch):raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
    if old and old.role!=role:auth.revoke_refresh_tokens(uid,app=gateway.app)

    @transactional
    def write(transaction):
        current=binding_ref.get(transaction=transaction)
        # Do not overwrite an edit made after this operator's preview.
        if current.exists!=previous.exists or (current.exists and current.to_dict()!=previous.to_dict()):raise RepositoryError('ACCOUNT_VERSION_CONFLICT')
        scope_ref=gateway.db.collection('ownerScopes').document(scope_id)
        scope=scope_ref.get(transaction=transaction)
        if old and not scope.exists:raise RepositoryError('ACCOUNT_SCOPE_NOT_READY',403)
        if scope.exists:
            data=scope.to_dict()
            if any(data.get(key)!=expected for key,expected in {'principal_id':uid,'status':'ACTIVE','lifecycle_epoch':value.owner_epoch}.items()):raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
            if data.get('auth_epoch',0)>value.auth_epoch:raise RepositoryError('ACCOUNT_EPOCH_ROLLBACK',403)
        transaction.set(scope_ref,{'scope_id':scope_id,'principal_id':uid,'kind':'USER','status':'ACTIVE',
            'lifecycle_epoch':value.owner_epoch,'auth_epoch':value.auth_epoch,'updated_at':firestore.SERVER_TIMESTAMP},merge=True)
        transaction.set(binding_ref,value.model_dump())
        transaction.set(gateway.db.collection('users').document(uid),{'schema_version':1,'display_name':user.display_name or '',
            'email_for_display':user.email or '', 'updated_at':firestore.SERVER_TIMESTAMP},merge=True)
    write(gateway.db.transaction(max_attempts=1))
    gateway._load_binding(uid)
    return {'uid':uid,'role':role,'owner_scope_id':scope_id,'status':'PROVISIONED','reauthentication_required':bool(old and old.role!=role)}
