// Prévia da timeline (F3-T15b, passo 1): toca o proxy 360p do clipe sob o cursor. Sem proxy ainda,
// mostra o aviso e o cursor segue o relógio. Enquanto toca, o cursor avança com o tempo real.
import { useEffect, useRef } from 'react';

import { t } from '@/lib/i18n';

import { clipAtFrame, totalFrames, type TimelineDoc } from './types';

interface PreviewPlayerProps {
  projectId: string;
  doc: TimelineDoc;
  proxyByAsset: Record<string, string | null>;
  playhead: number;
  playing: boolean;
  onAdvance: (frames: number) => void;
  onEnd: () => void;
}

/** Tolerância de sincronia: a prévia só é corrigida se desviar mais de 2 quadros do cursor. */
export const DRIFT_FRAMES = 2;

export function PreviewPlayer(props: PreviewPlayerProps) {
  const { projectId, doc, proxyByAsset, playhead, playing, onAdvance, onEnd } = props;
  const video = useRef<HTMLVideoElement | null>(null);
  const clip = clipAtFrame(doc, playhead);
  const proxyId = clip ? (proxyByAsset[clip.asset_id] ?? null) : null;
  const src = proxyId ? `/api/v1/projects/${projectId}/assets/${proxyId}/content` : null;

  // Posição dentro do clipe, em segundos, e correção de desvio.
  useEffect(() => {
    const element = video.current;
    if (element === null || clip === undefined || src === null) return;
    const target = (playhead - clip.start_frame) / doc.fps;
    if (!playing || Math.abs(element.currentTime - target) * doc.fps > DRIFT_FRAMES) {
      element.currentTime = target;
    }
  }, [playhead, playing, clip, src, doc.fps]);

  // Callbacks sempre atuais, sem recriar o laço a cada render.
  const advanceRef = useRef(onAdvance);
  const endRef = useRef(onEnd);
  useEffect(() => {
    advanceRef.current = onAdvance;
    endRef.current = onEnd;
  });

  // Tocar: avança o cursor com o tempo real, em quadros inteiros.
  const fps = doc.fps;
  useEffect(() => {
    const element = video.current;
    if (!playing) {
      element?.pause();
      return undefined;
    }
    void element?.play().catch(() => undefined);
    let carry = 0;
    let last = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      carry += ((now - last) * fps) / 1000;
      last = now;
      const whole = Math.floor(carry);
      if (whole > 0) {
        carry -= whole;
        advanceRef.current(whole);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      element?.pause();
    };
  }, [playing, fps]);

  // Fim da timeline: para de tocar.
  const total = totalFrames(doc);
  useEffect(() => {
    if (playing && playhead >= total) endRef.current();
  }, [playhead, playing, total]);

  return (
    <div className="flex flex-col gap-2">
      {src !== null ? (
        <video
          ref={video}
          src={src}
          muted
          playsInline
          aria-label={t('editor.preview.label')}
          className="max-h-72 w-full rounded-md border border-border bg-black"
        />
      ) : (
        <div className="flex h-40 items-center justify-center rounded-md border border-border bg-surface text-sm text-muted">
          {t('editor.preview.pending')}
        </div>
      )}
    </div>
  );
}
