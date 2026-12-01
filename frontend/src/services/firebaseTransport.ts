import { ReviewError } from './review';

const REQUEST_TIMEOUT_MS = 30_000;

// Buffer under the same deadline as token acquisition and response headers.
// Returning the original Response would leave json()/blob() outside that limit.
async function bufferedResponse(response: Response, signal: AbortSignal) {
  const contentType = response.headers.get('Content-Type')?.split(';')[0];
  const limit = contentType === 'image/png' ? 32 * 1024 * 1024 : contentType === 'audio/wav' ? 10 * 1024 * 1024 : 2 * 1024 * 1024;
  const reader = response.body?.getReader();
  if (!reader) return response;
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener('abort', cancel, { once: true });
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    signal.throwIfAborted();
    if (Number(response.headers.get('Content-Length')) > limit) throw new ReviewError('RESPONSE_BYTES_LIMIT');
    while (true) {
      const part = await reader.read();
      signal.throwIfAborted();
      if (part.done) break;
      size += part.value.byteLength;
      if (size > limit) throw new ReviewError('RESPONSE_BYTES_LIMIT');
      chunks.push(part.value);
    }
    const bytes = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    const headers = new Headers(response.headers);
    headers.delete('Content-Encoding'); headers.delete('Content-Length');
    return new Response(bytes.buffer, { status: response.status, statusText: response.statusText, headers });
  } catch (error) { cancel(); throw error; }
  finally { signal.removeEventListener('abort', cancel); reader.releaseLock(); }
}

export async function requestWithDeadline(path: string, method: string, body: unknown, getToken: () => Promise<string>, signal?: AbortSignal) {
  if (signal?.aborted) throw new ReviewError('REQUEST_CANCELLED');
  const controller = new AbortController();
  const write = !['GET', 'HEAD'].includes(method.toUpperCase());
  let dispatched = false;
  let interrupt!: (error: ReviewError) => void;
  const interrupted = new Promise<never>((_resolve, reject) => { interrupt = reject; });
  const cancel = (code: string) => {
    interrupt(new ReviewError(code, write && dispatched));
    controller.abort();
  };
  const externalAbort = () => cancel('REQUEST_CANCELLED');
  const timer = setTimeout(() => cancel('REQUEST_TIMEOUT'), REQUEST_TIMEOUT_MS);
  signal?.addEventListener('abort', externalAbort, { once: true });
  const run = async () => {
    controller.signal.throwIfAborted();
    const token = await getToken();
    controller.signal.throwIfAborted();
    dispatched = true;
    const response = await fetch(path, { method, credentials: 'omit', cache: 'no-store', redirect: 'error', signal: controller.signal,
      headers: { Authorization: 'Bearer ' + token, ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined });
    controller.signal.throwIfAborted();
    const buffered = await bufferedResponse(response, controller.signal);
    if (!buffered.ok) {
      const value = await buffered.json().catch(() => ({}));
      throw new ReviewError(value.code ?? 'FIREBASE_UNAVAILABLE', write && buffered.status >= 500);
    }
    return buffered;
  };
  try { return await Promise.race([run(), interrupted]); }
  catch (error) {
    if (error instanceof ReviewError) {
      if (error.code === 'RESPONSE_BYTES_LIMIT' && write && dispatched) throw new ReviewError(error.code, true);
      throw error;
    }
    throw new ReviewError('CONNECTION_UNKNOWN', write && dispatched);
  } finally { clearTimeout(timer); signal?.removeEventListener('abort', externalAbort); }
}
