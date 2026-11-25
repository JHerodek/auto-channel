// Prévia da timeline (F3-T15b, passo 1): toca o proxy 360p do clipe sob o cursor e o áudio
// mestre. O ÁUDIO MANDA NO RELÓGIO: enquanto toca, cursor = `audio.currentTime × fps` e o vídeo
// acompanha (corrigido se desviar mais de 2 quadros). Sem áudio mestre, o cursor segue o relógio
// da parede. A posição no vídeo soma o ponto de entrada do clipe (`in_frame`).
import { useEffect, useRef, useState } from 'react';

import { t } from '@/lib/i18n';

import { fadeEnvelope } from './audioEnvelope';
import { TextOverlay } from './text/TextOverlay';
import { clipAtFrame, totalFrames, type TimelineDoc } from './types';

interface PreviewPlayerProps {
  projectId: string;
  doc: TimelineDoc;
  proxyByAsset: Record<string, string | null>;
  playhead: number;
  playing: boolean;
  /** O relógio andou: novo quadro absoluto do cursor. */
  onFrame: (frame: number) => void;
  onEnd: () => void;
}

/** Tolerância de sincronia: a prévia só é corrigida se desviar mais de 2 quadros do cursor. */
export const DRIFT_FRAMES = 2;

const HAVE_METADATA = 1;
const HAVE_CURRENT_DATA = 2;

/** Posiciona a mídia; se os metadados ainda não chegaram, espera `loadedmetadata` (senão o navegador ignora). */
function seekMedia(element: HTMLMediaElement, seconds: number): () => void {
  if (element.readyState >= HAVE_METADATA) {
    element.currentTime = seconds;
    return () => undefined;
  }
  const onReady = () => {
    element.currentTime = seconds;
  };
  element.addEventListener('loadedmetadata', onReady, { once: true });
  return () => {
    element.removeEventListener('loadedmetadata', onReady);
  };
}

export function PreviewPlayer(props: PreviewPlayerProps) {
  const { projectId, doc, proxyByAsset, playhead, playing, onFrame, onEnd } = props;
  const video = useRef<HTMLVideoElement | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const frameRef = useRef<HTMLDivElement | null>(null);
  const [frameHeight, setFrameHeight] = useState(0);
  const clip = clipAtFrame(doc, playhead);
  const proxyId = clip ? (proxyByAsset[clip.asset_id] ?? null) : null;
  const src = proxyId ? `/api/v1/projects/${projectId}/assets/${proxyId}/content` : null;
  const masterId = doc.audio.master_asset_id;
  const masterSrc = masterId ? `/api/v1/projects/${projectId}/assets/${masterId}/content` : null;
  const total = totalFrames(doc);
  const fps = doc.fps;

  // Callbacks e cursor sempre atuais, sem recriar os laços a cada render.
  const frameCb = useRef(onFrame);
  const endCb = useRef(onEnd);
  const playheadRef = useRef(playhead);
  useEffect(() => {
    frameCb.current = onFrame;
    endCb.current = onEnd;
    playheadRef.current = playhead;
  });

  // Altura do quadro de prévia, para o texto ter o mesmo tamanho relativo do render.
  useEffect(() => {
    const element = frameRef.current;
    if (element === null || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) setFrameHeight(entry.contentRect.height);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);

  // Áudio mestre: segue o cursor quando parado ou se desviar; volume = fades × volume do clipe
  // (aproximação: o navegador não amplifica acima de 100% e não faz ducking).
  useEffect(() => {
    const element = audio.current;
    if (element === null || masterSrc === null) return undefined;
    const gain = fadeEnvelope(playhead, total, doc.audio.fade_in_frames, doc.audio.fade_out_frames);
    element.volume = Math.min(1, Math.max(0, gain * (clip?.volume ?? 1)));
    const target = playhead / fps;
    if (!playing || Math.abs(element.currentTime - target) * fps > DRIFT_FRAMES) {
      return seekMedia(element, target);
    }
    return undefined;
  }, [
    playhead,
    playing,
    masterSrc,
    total,
    fps,
    clip?.volume,
    doc.audio.fade_in_frames,
    doc.audio.fade_out_frames,
  ]);

  // Vídeo: posição na fonte = (cursor − início do clipe + ponto de entrada) / fps.
  useEffect(() => {
    const element = video.current;
    if (element === null || clip === undefined || src === null) return undefined;
    const target = (playhead - clip.start_frame + clip.in_frame) / fps;
    if (!playing || Math.abs(element.currentTime - target) * fps > DRIFT_FRAMES) {
      return seekMedia(element, target);
    }
    return undefined;
  }, [playhead, playing, clip, src, fps]);

  // Tocar/pausar as mídias (e retomar o vídeo quando o clipe, e com ele o src, muda).
  useEffect(() => {
    const element = video.current;
    const sound = audio.current;
    if (!playing) {
      element?.pause();
      sound?.pause();
      return undefined;
    }
    void element?.play().catch(() => undefined);
    void sound?.play().catch(() => undefined);
    return () => {
      element?.pause();
      sound?.pause();
    };
  }, [playing, src, masterSrc]);

  // Relógio: o áudio manda. `timeupdate` e um laço por quadro leem `audio.currentTime`.
  useEffect(() => {
    if (!playing) return undefined;
    const sound = audio.current;
    if (sound !== null && masterSrc !== null) {
      const sync = () => {
        frameCb.current(Math.round(sound.currentTime * fps));
      };
      const onEnded = () => {
        endCb.current();
      };
      sound.addEventListener('timeupdate', sync);
      sound.addEventListener('ended', onEnded);
      let raf = 0;
      const loop = () => {
        // Só confia no relógio depois que o áudio tem dados: antes disso `currentTime` é 0.
        if (!sound.paused && sound.readyState >= HAVE_CURRENT_DATA) sync();
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
      return () => {
        cancelAnimationFrame(raf);
        sound.removeEventListener('timeupdate', sync);
        sound.removeEventListener('ended', onEnded);
      };
    }
    // Sem áudio mestre: relógio da parede.
    let carry = 0;
    let last = performance.now();
    let current = playheadRef.current;
    let raf = 0;
    const tick = (now: number) => {
      carry += ((now - last) * fps) / 1000;
      last = now;
      const whole = Math.floor(carry);
      if (whole > 0) {
        carry -= whole;
        current += whole;
        frameCb.current(current);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
    };
  }, [playing, masterSrc, fps]);

  // Fim da timeline: para de tocar.
  useEffect(() => {
    if (playing && playhead >= total) endCb.current();
  }, [playhead, playing, total]);

  const activeTexts = doc.texts.filter(
    (text) => playhead >= text.start_frame && playhead < text.start_frame + text.frame_count,
  );
  return (
    <div ref={frameRef} className="relative flex flex-col gap-2">
      {masterSrc !== null ? (
        <audio ref={audio} src={masterSrc} preload="auto" className="hidden" />
      ) : null}
      {src !== null ? (
        <video
          ref={video}
          src={src}
          muted
          playsInline
          aria-label={t('editor.preview.label')}
          className="max-h-72 w-full rounded-md border border-border bg-surface-2"
        />
      ) : (
        <div
          role="status"
          className="flex h-40 items-center justify-center rounded-md border border-border bg-surface text-sm text-muted"
        >
          {t('editor.preview.pending')}
        </div>
      )}
      <TextOverlay texts={activeTexts} height={frameHeight} />
    </div>
  );
}
