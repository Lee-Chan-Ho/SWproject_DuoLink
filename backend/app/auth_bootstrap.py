"""Product verifier boundary; Firebase creation and ownership stay in media_bootstrap.

No verifier is synthesized here. With Firebase configured and no injected verifier,
media_bootstrap creates the existing FirebaseGateway during lifespan and closes it.
"""
from app.media_bootstrap import Settings
from app.media_api.access import SessionVerifier


def configured_verifier(settings: Settings, verifier: SessionVerifier | None):
    if settings.firebase_project_id is not None and not settings.firebase_project_id.strip():
        raise ValueError('Firebase project id must not be empty')
    if verifier is not None and not callable(getattr(verifier, 'verify', None)):
        raise TypeError('Injected session verifier must provide verify(request)')
    return verifier