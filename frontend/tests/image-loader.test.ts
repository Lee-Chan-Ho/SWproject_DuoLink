// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadSceneImage } from '../src/services/media/imageLoader';

class TestImage {
  static latest: TestImage;
  src = ''; onload: (() => void) | null = null; onerror: (() => void) | null = null;
  decode = vi.fn().mockResolvedValue(undefined);
  constructor() { TestImage.latest = this; }
}
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });
describe('bounded image decoding', () => {
  it('waits for decoding and rejects an invalid decoded image', async () => {
    vi.stubGlobal('Image', TestImage);
    const result = loadSceneImage('/media/a.png', new AbortController().signal);
    TestImage.latest.decode.mockRejectedValue(new Error('invalid bytes'));
    const rejected = expect(result).rejects.toThrow('IMAGE_DECODE_FAILED');
    TestImage.latest.onload!(); await rejected;
  });
  it('times out a server that never completes the image', async () => {
    vi.useFakeTimers(); vi.stubGlobal('Image', TestImage);
    const result = loadSceneImage('/media/a.png', new AbortController().signal);
    const rejected = expect(result).rejects.toThrow('IMAGE_TIMEOUT');
    await vi.advanceTimersByTimeAsync(8000); await rejected;
    expect(TestImage.latest.src).toBe('');
  });
  it('cancels an old context load and detaches its handlers', async () => {
    vi.stubGlobal('Image', TestImage);
    const controller = new AbortController();
    const result = loadSceneImage('/media/a.png', controller.signal);
    const rejected = expect(result).rejects.toThrow('IMAGE_CANCELLED'); controller.abort(); await rejected;
    expect(TestImage.latest.onload).toBeNull(); expect(TestImage.latest.onerror).toBeNull();
  });
});
