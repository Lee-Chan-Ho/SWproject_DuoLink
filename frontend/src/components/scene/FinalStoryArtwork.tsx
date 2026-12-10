import {useEffect, useRef, useState} from 'react';
import type {ArtworkSlot, FinalBackendApi} from '../../services/game/finalBackend';

type Images = Partial<Record<ArtworkSlot, string>>;
type Visible = Partial<Record<ArtworkSlot, {id: string; url: string}>>;
type Frame = {api: FinalBackendApi; session: string; context: string; images: Images};
type ImageFailure = {
  api: FinalBackendApi; session: string; context: string;
  discard: (slot: ArtworkSlot, url: string) => void;
};

export function FinalStoryArtwork({api, session, context, backgroundOnly = false, characterEntrance = false, openingStill = false, locationStill}: {
  api: FinalBackendApi;
  session: string;
  context: string;
  backgroundOnly?: boolean;
  characterEntrance?: boolean;
  openingStill?: boolean;
  locationStill?: string;
}) {
  const [frame, setFrame] = useState<Frame>({api, session, context, images: {}});
  // Do not expose a previous effect's URLs while a new context/account is rendering.
  const currentFrame = frame.api === api && frame.session === session && frame.context === context;
  const images: Images = currentFrame ? frame.images : {};
  const imageFailure = useRef<ImageFailure | null>(null);
  const [loadedCharacter, setLoadedCharacter] = useState<string>();
  const [epilogue, setEpilogue] = useState(false);
  const [failure, setFailure] = useState(false);
  const [pending, setPending] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [openingStillFailed, setOpeningStillFailed] = useState(false);
  const [locationStillFailed, setLocationStillFailed] = useState(false);
  const showOpeningStill = openingStill && !openingStillFailed;
  const showLocationStill = Boolean(locationStill) && !locationStillFailed;

  useEffect(() => {
    if (showOpeningStill) return;
    const controller = new AbortController();
    const visible: Visible = {};
    // Failed IDs require explicit retry or a new manifest ID, not repeated downloads.
    const failedIds = new Map<ArtworkSlot, string>();
    let timer: number | undefined;
    let polling = false;
    let loading = false;

    function replaceVisible(next: Visible) {
      for (const slot of Object.keys(visible) as ArtworkSlot[]) {
        if (next[slot]?.url !== visible[slot]!.url) URL.revokeObjectURL(visible[slot]!.url);
        delete visible[slot];
      }
      Object.assign(visible, next);
      setFrame({api, session, context, images: Object.fromEntries(
        Object.entries(visible).map(([slot, item]) => [slot, item.url]))});
      if (!visible.cg || !visible.epilogue) setEpilogue(false);
    }

    const handler: ImageFailure = {api, session, context, discard(slot, url) {
      const entry = visible[slot];
      if (controller.signal.aborted || !entry || entry.url !== url) return;
      failedIds.set(slot, entry.id);
      const next = {...visible}; delete next[slot];
      replaceVisible(next);
      setFailure(true);
    }};
    imageFailure.current = handler;
    setFrame({api, session, context, images: {}});
    setEpilogue(false); setFailure(false); setPending(false);

    async function load() {
      if (controller.signal.aborted || loading) return;
      loading = true;
      const created: string[] = [];
      try {
        const {slots, pending: generating} = await api.artworkManifest(session, context, controller.signal);
        if (controller.signal.aborted) return;
        // Keep approved event CGs and the current player's private artwork ahead of location fallbacks.
        const selected: Partial<Record<ArtworkSlot, string>> = showLocationStill && !slots.cg
          && !Object.values(slots).some(id => id.startsWith('local:')) ? {} : slots;
        const entries = Object.entries(selected) as [ArtworkSlot, string][];
        for (const [slot, id] of failedIds) if (selected[slot] !== id) failedIds.delete(slot);
        const updated = await Promise.all(entries
          .filter(([slot, id]) => visible[slot]?.id !== id && failedIds.get(slot) !== id)
          .map(async ([slot, id]) => ({slot, id,
            blob: await api.artworkImage(session, context, controller.signal, slot).catch(() => null)})));
        if (controller.signal.aborted) return;
        for (const item of updated) if (!item.blob) failedIds.set(item.slot, item.id);

        const nextVisible: Visible = {};
        for (const [slot, id] of entries) {
          const existing = visible[slot];
          if (existing?.id === id) {
            nextVisible[slot] = existing;
            continue;
          }
          const loaded = updated.find(item => item.slot === slot && item.id === id);
          if (loaded?.blob && failedIds.get(slot) !== id) {
            const url = URL.createObjectURL(loaded.blob); created.push(url);
            nextVisible[slot] = {id, url};
          }
        }
        replaceVisible(nextVisible);
        created.length = 0; // The current effect now owns these URLs.
        setFailure(entries.some(([slot]) => !nextVisible[slot]));
        polling = Boolean(generating);
        setPending(polling);
        if (polling) timer = window.setTimeout(() => { void load(); }, 2000);
      } catch {
        for (const url of created) URL.revokeObjectURL(url);
        if (controller.signal.aborted) return;
        // A failed/unauthorized/stale manifest cannot authorize cached private images.
        replaceVisible({});
        setFailure(true); polling = false; setPending(false);
        window.clearTimeout(timer); // Resume only through the explicit retry action.
      } finally {
        loading = false;
      }
    }
    void load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      if (imageFailure.current === handler) imageFailure.current = null;
      for (const item of Object.values(visible)) URL.revokeObjectURL(item.url);
    };
  }, [api, session, context, attempt, showOpeningStill, showLocationStill]);

  function imageError(slot: ArtworkSlot, url: string | undefined) {
    const handler = imageFailure.current;
    if (url && handler?.api === api && handler.session === session && handler.context === context) {
      handler.discard(slot, url);
    }
  }

  const retry = currentFrame && failure && <div className="final-artwork-retry">
    <span role="status">장면을 불러오지 못했어요.</span>
    <button type="button" className="text-button" onClick={() => {
      setFrame({api, session, context, images: {}});
      setFailure(false); setPending(false); setEpilogue(false); setAttempt(value => value + 1);
    }}>장면 다시 불러오기</button>
  </div>;
  const generationNotice = currentFrame && pending && !failure && <p className="final-artwork-retry" role="status">장면 이미지를 만들고 있어요.</p>;

  const narrationBackdrop = <img className="final-artwork-backdrop"
    src="/media/backgrounds/school-courtyard-v1.png" alt=""/>;
  if (backgroundOnly) return narrationBackdrop;

  if (showOpeningStill) return <>
    {characterEntrance && narrationBackdrop}
    <img className="final-artwork-backdrop final-artwork-opening"
      src={`${import.meta.env.BASE_URL}media/backgrounds/first-meeting-classroom-v2.webp`}
      alt="강의실에서 먼저 인사를 건네는 한서윤" data-entrance={characterEntrance || undefined}
      onError={() => setOpeningStillFailed(true)} />
  </>;

  if (images.cg) {
    const showEpilogue = epilogue && Boolean(images.epilogue);
    const url = showEpilogue ? images.epilogue : images.cg;
    return <>
      <img key={url} className="final-artwork-backdrop final-artwork-cg" src={url}
        alt={showEpilogue ? '결혼식 단체사진' : '이야기의 주요 장면'}
        onError={() => imageError(showEpilogue ? 'epilogue' : 'cg', url)} />
      {images.epilogue && <button type="button" className="secondary-button final-artwork-next"
        onClick={() => setEpilogue(!epilogue)}>
        {showEpilogue ? '프러포즈 장면 보기' : '결혼식 사진 보기'}
      </button>}
      {retry}
    </>;
  }
  if (showLocationStill && !images.background && !images.character) return <>
    <img className="final-artwork-backdrop final-artwork-opening" src={locationStill} alt=""
      onError={() => setLocationStillFailed(true)} />
    {generationNotice}
  </>;
  return <>
    {characterEntrance && narrationBackdrop}
    {images.background && <img key={images.background} className="final-artwork-backdrop" src={images.background} alt=""
      data-entrance={characterEntrance || undefined} onError={() => imageError('background', images.background)} />}
    {images.character && <img key={images.character} className="final-artwork-character" src={images.character} alt="한서윤"
      data-entrance={characterEntrance ? (loadedCharacter === images.character ? 'reveal' : 'loading') : undefined}
      onLoad={() => setLoadedCharacter(images.character)} onError={() => imageError('character', images.character)} />}
    {generationNotice}
    {retry}
  </>;
}
