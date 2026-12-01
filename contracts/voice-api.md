# Private role-A voice API — development contract v0.1

Opt-in `DUOLINK_VOICE=1`; off by default. Uses the existing current Firebase bearer
and scope verifier. Identity/scope overrides are forbidden. Every write requires
the same-origin browser Origin; cookies are not used. Responses are private/no-store.
No route starts a model or uploads a file to a cloud provider.

| Route | Body / result |
|---|---|
| GET /api/voice/profile | profile or null, monotonic account revision, engine_configured, engine_verified=false, mode=DEVELOPMENT_CONFIRMED |
| POST /api/voice/profile | request_id, sample_id, expected_revision, consent_version=server-voice-v1, server_storage_and_synthesis_consent=true, audio_base64, optional reference_text; returns profile metadata |
| POST /api/voice/profiles/{id}/delete | expected_version; revoke and delete private reference/result files, cancel associated jobs; repeated deletion is idempotent |
| POST /api/voice/synthesis | request_id, profile_id/version, session_id, context_id, message_id, text, source=DEVELOPMENT_CONFIRMED |
| GET /api/voice/jobs/{id} | job status and exact profile/session/context/message identifiers; no raw audio/path/transcript |
| POST /api/voice/jobs/{id}/cancel | cancel work and delete an available result |
| POST /api/voice/requests/cancel | request_id; durable cancellation even before enqueue, including duplicate-request aliases |
| GET /api/voice/jobs/{id}/content | owner-authenticated completed audio/wav; otherwise no content |

Registration additionally requires explicit UI consent and a click. Loading an
IndexedDB sample, requesting use, opening settings, and starting a game never
upload it. `sample_id` binds the profile to the local recording creation ID; it is
not an authentication credential. Expected account revision prevents delayed
registration from resurrecting a deleted/replaced profile. New registrations keep
normalized private PCM WAV and a supplied transcript. Features are transient in
the unverified engine candidate; persistent embeddings are not implemented.

Browser WebM/MP4 is decoded locally only on the registration click, converted to
mono 24kHz PCM16 WAV, then independently validated/normalized on the server.
Provisional limits: 5–60 seconds, source max 10MiB, PCM16 mono/stereo and recognized
16/22.05/24/44.1/48kHz rates, silence RMS <0.003 and >5% full-scale clipping rejected.
These thresholds are implementation defaults, not measured model-quality criteria.
POST requires a bounded Content-Length <=14,010,000 bytes; chunked uploads are
not accepted. Reference transcript <=2000 characters; synthesis text <=2000.

Jobs persist QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED/TIMED_OUT. Global waiting
bound 32; one voice inference at a time; 180-second lease/child deadline; automatic
retries zero and explicit retries <=3 attempts per profile/context/message. A later
worker marks expired RUNNING rows TIMED_OUT. Cancelled/deleted/old-auth-epoch
outputs cannot be committed. PCM results are independently decoded/normalized.
Job request deduplication does not promise cached playback of historical dialogue.

The controller remains the single playback queue. Only newly confirmed PLAYER
lines can request a clone. The adapter cancels waiting at 70 seconds and falls back
once before playback; after playback starts it never repeats a partial line from
the beginning. All required TTS switches, recording suspension, stop, context,
session, account and history fences remain in force. Basic browser TTS retains
its original start deadline. Voice failure never commits or blocks game state.

`engine_configured` only permits enqueue; it does not prove worker availability,
model installation, Korean quality, readiness, or actual B commit verification.
An isolated manually started worker is required. Actual model selection/performance,
browser format compatibility, real cloned playback and B message validation remain
unverified. This development source must be replaced by a negotiated B confirmation
contract before production use. Full account deletion and remote storage remain
separate team decisions; individual voice-profile deletion is implemented locally.

## Unified product boundary

The integrated product leaves voice and engine configuration off by default. Even when both environment flags are explicitly enabled, DEVELOPMENT_CONFIRMED synthesis remains closed because B session/message ownership has not been integrated. Only an isolated validation factory may explicitly pass allow_development_voice=True with synthetic principals/audio/engine. This is not a public request field or an environment switch and is never enabled by the product launcher. No local_b_* context is sent from BackendGamePage to voice or media APIs. Voice POST bodies are bounded before JSON parsing, including actual received bytes.
