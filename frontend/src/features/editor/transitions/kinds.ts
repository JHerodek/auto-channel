// Tipos de transição oferecidos no editor (F3-T18, passo 2).
// TODO(F3-T18): a lista deve vir de `GET /api/v1/render/transitions`, que lê o FFmpeg fixado em
// `ffmpeg.lock`. O endpoint ainda não existe no backend; até lá vale esta lista fixa.
export const TRANSITION_KINDS = [
  'none',
  'fade',
  'fadeblack',
  'dissolve',
  'wipeleft',
  'slideleft',
] as const;

export type TransitionKind = (typeof TRANSITION_KINDS)[number];

/** Duração padrão: meio segundo, em quadros inteiros. */
export function defaultTransitionFrames(fps: number): number {
  return Math.round(fps / 2);
}

/**
 * Quadros que a transição "consome" de cada clipe vizinho: o compilador arredonda a duração para
 * par e tira metade de cada lado (F3-T13).
 */
export function consumedPerSide(frames: number): number {
  return Math.ceil(frames / 2);
}
