import {useEffect, useState} from 'react';
import type {ArtworkSlot, FinalBackendApi} from '../../services/game/finalBackend';

type Images = Partial<Record<ArtworkSlot, string>>;

export function FinalStoryArtwork({api, session, context}: {
  api: FinalBackendApi;
  session: string;
  context: string;
}) {
  const [images, setImages] = useState<Images>({});
  const [epilogue, setEpilogue] = useState(false);
  const [failure, setFailure] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const urls: Images = {};
    async function load() {
      try {
        const files = await api.artwork(session, context, controller.signal);
        if (controller.signal.aborted) return;
        for (const file of files) {
          if (file) urls[file[0]] = URL.createObjectURL(file[1]);
        }
        setImages(urls);
        setFailure(files.some(file => file === null));
      } catch {
        if (!controller.signal.aborted) setFailure(true);
      }
    }
    void load();
    return () => {
      controller.abort();
      for (const url of Object.values(urls)) URL.revokeObjectURL(url);
    };
  }, [api, session, context, attempt]);

  function imageError(slot: ArtworkSlot) {
    setImages(current => ({...current, [slot]: undefined}));
    if (slot === 'epilogue') setEpilogue(false);
    setFailure(true);
  }

  const retry = failure && <div className="final-artwork-retry">
    <span role="status">장면을 불러오지 못했어요.</span>
    <button type="button" className="text-button" onClick={() => {
      setImages({}); setFailure(false); setEpilogue(false); setAttempt(value => value + 1);
    }}>장면 다시 불러오기</button>
  </div>;

  if (images.cg) {
    return <>
      <img className="final-artwork-backdrop final-artwork-cg" src={epilogue ? images.epilogue : images.cg}
        alt={epilogue ? '결혼식 단체사진' : '이야기의 주요 장면'} onError={() => imageError(epilogue ? 'epilogue' : 'cg')} />
      {images.epilogue && <button type="button" className="secondary-button final-artwork-next"
        onClick={() => setEpilogue(!epilogue)}>
        {epilogue ? '프러포즈 장면 보기' : '결혼식 사진 보기'}
      </button>}
      {retry}
    </>;
  }
  return <>
    {images.background && <img className="final-artwork-backdrop" src={images.background} alt="" onError={() => imageError('background')} />}
    {images.character && <img className="final-artwork-character" src={images.character} alt="한서윤" onError={() => imageError('character')} />}
    {retry}
  </>;
}
