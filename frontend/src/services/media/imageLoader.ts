/** Preload and decode before presentation, with bounded waiting and cancellation. */
export function loadSceneImage(url: string, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    let settled = false;
    const finish = (error?: Error) => {
      if (settled) return;
      settled = true; clearTimeout(timer); signal.removeEventListener('abort', abort);
      image.onload = null; image.onerror = null;
      if (error) { image.src = ''; reject(error); } else resolve();
    };
    const abort = () => finish(new Error('IMAGE_CANCELLED'));
    const timer = setTimeout(() => finish(new Error('IMAGE_TIMEOUT')), 8000);
    image.onload = () => { void image.decode().then(() => finish(), () => finish(new Error('IMAGE_DECODE_FAILED'))); };
    image.onerror = () => finish(new Error('IMAGE_LOAD_FAILED'));
    signal.addEventListener('abort', abort, { once: true });
    if (signal.aborted) abort(); else image.src = url;
  });
}
