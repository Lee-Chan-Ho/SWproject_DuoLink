import {useEffect, useId, useRef, useState} from 'react';
import {readReferencePhoto, saveReferencePhoto} from '../../services/game/referencePhoto';

const types = ['image/jpeg', 'image/png', 'image/webp'];
const maxBytes = 8 * 1024 * 1024;

export function PlayerReferencePhoto({sessionId, draft, onDraft, onBusy, disabled}: {
  sessionId?: string;
  draft?: Blob | null;
  onDraft?: (photo: Blob | null) => void;
  onBusy: (busy: boolean) => void;
  disabled: boolean;
}) {
  const inputId = useId();
  const [saved, setSaved] = useState<Blob | null>(null);
  const [preview, setPreview] = useState<string>();
  const [loading, setLoading] = useState(Boolean(sessionId));
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState('');
  const alive = useRef(false);
  const photo = sessionId ? saved : draft;

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; onBusy(false); };
  }, [onBusy]);

  useEffect(() => {
    if (!sessionId) return;
    let current = true;
    readReferencePhoto(sessionId)
      .then(value => { if (current) setSaved(value); })
      .catch(() => { if (current) setError('이 브라우저에서 저장된 사진을 읽을 수 없어요.'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [sessionId]);

  useEffect(() => {
    if (!photo) { setPreview(undefined); return; }
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  async function change(file: File | null) {
    setError('');
    setProcessing(true);
    onBusy(true);
    try {
      let next: Blob | null = null;
      if (file) {
        if (!types.includes(file.type) || !file.size || file.size > maxBytes) {
          throw new Error('8MB 이하의 JPG, PNG 또는 WebP 사진을 선택해 주세요.');
        }
        const bitmap = await createImageBitmap(file).catch(() => null);
        if (!bitmap) throw new Error('사진을 읽을 수 없어요. 다른 이미지 파일을 선택해 주세요.');
        const pixels = bitmap.width * bitmap.height;
        bitmap.close();
        if (pixels > 24_000_000) throw new Error('사진의 해상도가 너무 높아요. 크기를 줄여서 다시 선택해 주세요.');
        next = file.slice(0, file.size, file.type);
      }
      if (!alive.current) return;
      if (sessionId) {
        await saveReferencePhoto(sessionId, next).catch(() => {
          throw new Error('이 브라우저에서 사진을 저장하거나 삭제할 수 없어요.');
        });
        if (alive.current) setSaved(next);
      } else {
        onDraft?.(next);
      }
    } catch (failure) {
      if (alive.current) setError(failure instanceof Error ? failure.message : '사진을 처리하지 못했어요.');
    } finally {
      if (alive.current) { setProcessing(false); onBusy(false); }
    }
  }

  const locked = disabled || loading || processing;
  return <fieldset className="final-reference-photo">
    <legend>내 모습 참고 사진 <span>(선택)</span></legend>
    <p id={inputId + '-note'}>나중에 이야기나 엔딩 이미지를 만들 때 참고할 사진입니다. 이 브라우저에만 저장됩니다.</p>
    {preview && <img src={preview} alt="선택한 내 모습 참고 사진"/>}
    {loading && <p role="status">저장된 사진을 확인하고 있어요…</p>}
    {processing && <p role="status">사진을 처리하고 있어요…</p>}
    {error && <p role="alert">{error}</p>}
    <div className="final-reference-actions">
      <label htmlFor={inputId}>{photo ? '참고 사진 바꾸기' : '참고 사진 선택'}</label>
      <input id={inputId} type="file" accept={types.join(',')} aria-describedby={inputId + '-note'} disabled={locked}
        onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          if (file) void change(file);
        }}/>
      {photo && <button type="button" className="text-button" disabled={locked} onClick={()=>void change(null)}>사진 삭제</button>}
    </div>
  </fieldset>;
}
