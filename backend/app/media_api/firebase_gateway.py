"""Real Admin SDK connection. No Analytics/Storage client and no automatic user creation."""
import asyncio
import os
from uuid import uuid4
import firebase_admin
from firebase_admin import auth,credentials,firestore
from firebase_admin.exceptions import FirebaseError
from google.api_core import exceptions as cloud_errors
from pydantic import ValidationError
from app.image_manager.repository import RepositoryError
from app.media_api.firebase_accounts import FirebaseAccountBinding,FirebaseSessionVerifier,VerifiedFirebaseIdentity
from app.media_api.schemas import RegisterScope


def cloud_failure(error):
    if isinstance(error,cloud_errors.NotFound):return RepositoryError('FIRESTORE_DATABASE_NOT_READY',503)
    if isinstance(error,cloud_errors.PermissionDenied):
        if any(getattr(detail,'reason',None)=='SERVICE_DISABLED' for detail in error.details):return RepositoryError('FIRESTORE_API_DISABLED',503)
        return RepositoryError('FIREBASE_PERMISSION_REQUIRED',503)
    return RepositoryError('FIREBASE_UNAVAILABLE',503)


class FirebaseGateway:
    def __init__(self,project_id,repository,*,key_path=None):
        path=key_path or os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        if not path:raise RepositoryError('FIREBASE_CREDENTIALS_NOT_CONFIGURED',503)
        try:credential=credentials.Certificate(path)
        except (ValueError,OSError):raise RepositoryError('FIREBASE_CREDENTIALS_INVALID',503) from None
        if credential.project_id!=project_id:raise RepositoryError('FIREBASE_PROJECT_MISMATCH',503)
        self.project_id,self.repository=project_id,repository
        self.app=firebase_admin.initialize_app(credential,{'projectId':project_id,'httpTimeout':10},name='duolink-'+uuid4().hex)
        self.db=firestore.client(app=self.app)
        self.verifier=FirebaseSessionVerifier(verify_identity=self.verify_identity,load_binding=self.load_binding)

    async def verify_identity(self,token):
        def verify():
            # Fresh tokens can be a few seconds ahead of the local PC clock.
            # SDK caps this tolerance at 60s; expiry/revocation remain enforced.
            try:value=auth.verify_id_token(token,app=self.app,check_revoked=True,clock_skew_seconds=30)
            except (auth.InvalidIdTokenError,auth.ExpiredIdTokenError,auth.RevokedIdTokenError,auth.UserDisabledError,ValueError) as error:
                raise RepositoryError('UNAUTHORIZED',401) from error
            except FirebaseError as error:raise RepositoryError('FIREBASE_AUTH_UNAVAILABLE',503) from error
            return VerifiedFirebaseIdentity(value['uid'],float(value['exp']),value.get('firebase',{}).get('sign_in_provider'),value.get('email'))
        return await asyncio.to_thread(verify)

    def _mirror_scope(self,binding,remote):
        if any(remote.get(key)!=value for key,value in {'scope_id':binding.owner_scope_id,'principal_id':binding.uid,'status':'ACTIVE',
            'lifecycle_epoch':binding.owner_epoch,'auth_epoch':binding.auth_epoch}.items()):raise RepositoryError('ACCOUNT_SCOPE_NOT_READY',403)
        with self.repository.transaction() as con:
            # Partial recovery can retain a deletion journal without its scopes
            # row. Check the durable fence before either insertion or update.
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='storage_deletions'").fetchone() and con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(binding.owner_scope_id,)).fetchone():
                raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
            row=con.execute('SELECT * FROM scopes WHERE scope_id=?',(binding.owner_scope_id,)).fetchone()
            if row is None:
                # A fresh server-owned remote scope is required. Never infer one
                # from an email, browser role, or an orphan asset manifest.
                con.execute("INSERT INTO scopes(scope_id,kind,principal_id,auth_epoch,lifecycle_epoch) VALUES(?,'USER',?,?,?)",
                    (binding.owner_scope_id,binding.uid,binding.auth_epoch,binding.owner_epoch))
            else:
                if row['status']!='ACTIVE' or row['principal_id']!=binding.uid or row['kind']!='USER' or row['lifecycle_epoch']!=binding.owner_epoch or row['auth_epoch']>binding.auth_epoch:
                    raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
                con.execute('UPDATE scopes SET auth_epoch=? WHERE scope_id=?',(binding.auth_epoch,binding.owner_scope_id))

    def _load_binding(self,uid):
        try:
            snapshot=self.db.collection('accountBindings').document(uid).get(timeout=10,retry=None)
            if not snapshot.exists:return None
            binding=FirebaseAccountBinding.model_validate(snapshot.to_dict())
            if binding.uid!=uid:raise RepositoryError('ACCOUNT_BINDING_INVALID',403)
            if binding.status!='ACTIVE':return binding
            scope=self.db.collection('ownerScopes').document(binding.owner_scope_id).get(timeout=10,retry=None)
            if not scope.exists:raise RepositoryError('ACCOUNT_SCOPE_NOT_READY',403)
            self._mirror_scope(binding,scope.to_dict());return binding
        except ValidationError as error:raise RepositoryError('ACCOUNT_BINDING_INVALID',403) from error
        except cloud_errors.GoogleAPICallError as error:raise cloud_failure(error) from error

    async def load_binding(self,uid):return await asyncio.to_thread(self._load_binding,uid)

    def updates_subscription(self, uid):
        try:
            snapshot = self.db.collection('updateSubscriptions').document(uid).get(timeout=10, retry=None)
            return bool(snapshot.exists and snapshot.to_dict().get('active') is True)
        except cloud_errors.GoogleAPICallError as error:
            raise cloud_failure(error) from error

    def remove_updates_subscription(self, uid):
        try:
            self.db.collection('updateSubscriptions').document(uid).delete(timeout=10, retry=None)
        except cloud_errors.GoogleAPICallError as error:
            raise cloud_failure(error) from error

    def readiness(self):
        result={'project_id':self.project_id,'credentials_initialized':True,'remote_writes':0,'storage_initialized':False,'analytics_initialized':False}
        try:
            page=auth.list_users(max_results=1,app=self.app)
            result['authentication']={'available':True,'has_registered_users':bool(page.users)}
        except FirebaseError as error:result['authentication']={'available':False,'code':'AUTHENTICATION_NOT_INITIALIZED' if 'CONFIGURATION_NOT_FOUND' in str(error) else error.code}
        try:
            docs=self.db.collection('accountBindings').limit(1).get(timeout=10,retry=None)
            result['firestore']={'available':True,'has_account_bindings':bool(docs)}
        except cloud_errors.GoogleAPICallError as error:result['firestore']={'available':False,'code':cloud_failure(error).code}
        return result

    def close(self):
        self.db.close();firebase_admin.delete_app(self.app)
