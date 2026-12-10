"""Bound voice POST bodies before parsing, including incorrect length/stream input."""
from starlette.responses import JSONResponse

MAX_VOICE_BODY = 14_010_000

class VoiceBodyLimit:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] != 'POST' or not scope['path'].startswith('/api/voice/'):
            return await self.app(scope, receive, send)
        headers = {key.lower(): value for key, value in scope['headers']}
        try: length = int(headers.get(b'content-length', b'-1'))
        except ValueError: length = -1
        async def reject():
            await JSONResponse(status_code=413, content={'code':'VOICE_REQUEST_BYTES_LIMIT'},
                headers={'Cache-Control':'private, no-store','Vary':'Cookie, Authorization'})(scope, receive, send)
        if not 0 <= length <= MAX_VOICE_BODY or b'transfer-encoding' in headers:
            return await reject()
        buffered = []
        total = 0
        while True:
            event = await receive()
            if event['type'] == 'http.disconnect': return
            total += len(event.get('body', b''))
            if total > length or total > MAX_VOICE_BODY: return await reject()
            buffered.append(event)
            if not event.get('more_body', False): break
        if total != length: return await reject()
        position = 0
        async def replay():
            nonlocal position
            if position < len(buffered):
                event = buffered[position]; position += 1; return event
            return await receive()
        await self.app(scope, replay, send)
