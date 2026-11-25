// Snap do playhead e das bordas (F3-T15b, passo 3). Função pura: o limiar é em pixels, então o
// alcance em quadros depende do zoom (quanto mais perto, maior o alcance em quadros).

export interface SnapResult {
  frame: number;
  snapped: boolean;
}

export const SNAP_THRESHOLD_PX = 8;

/** Ajusta `frame` ao alvo mais próximo, se estiver dentro de `thresholdPx` (convertido a quadros). */
export function snapFrame(
  frame: number,
  targets: number[],
  zoom: number,
  thresholdPx: number = SNAP_THRESHOLD_PX,
): SnapResult {
  const reach = thresholdPx / zoom;
  let best: number | null = null;
  for (const target of targets) {
    const distance = Math.abs(target - frame);
    if (distance <= reach && (best === null || distance < Math.abs(best - frame))) {
      best = target;
    }
  }
  return best === null ? { frame, snapped: false } : { frame: best, snapped: true };
}

/** Alvos de snap: bordas dos clipes, playhead, marcadores de cena e início/fim de textos. */
export function snapTargets(
  clips: { start_frame: number; frame_count: number }[],
  texts: { start_frame: number; frame_count: number }[],
  extra: number[],
): number[] {
  const values = new Set<number>([0]);
  for (const item of [...clips, ...texts]) {
    values.add(item.start_frame);
    values.add(item.start_frame + item.frame_count);
  }
  for (const value of extra) values.add(value);
  return [...values].sort((a, b) => a - b);
}

export interface SpanSnap {
  start: number;
  /** Quadro do alvo ao qual a borda grudou, para desenhar a guia; `null` se não grudou. */
  guide: number | null;
}

/** Gruda um trecho que se move: tenta a borda inicial e a final e fica com a mais próxima. */
export function snapSpan(
  start: number,
  count: number,
  targets: number[],
  zoom: number,
  thresholdPx: number = SNAP_THRESHOLD_PX,
): SpanSnap {
  const head = snapFrame(start, targets, zoom, thresholdPx);
  const tail = snapFrame(start + count, targets, zoom, thresholdPx);
  if (!head.snapped && !tail.snapped) return { start, guide: null };
  const headGap = head.snapped ? Math.abs(head.frame - start) : Number.POSITIVE_INFINITY;
  const tailGap = tail.snapped ? Math.abs(tail.frame - (start + count)) : Number.POSITIVE_INFINITY;
  return headGap <= tailGap
    ? { start: head.frame, guide: head.frame }
    : { start: tail.frame - count, guide: tail.frame };
}
