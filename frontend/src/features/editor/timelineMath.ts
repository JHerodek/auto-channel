// Matemática da timeline (F3-T15a, passo 1). Funções puras: quadros inteiros, sem ponto flutuante no documento.

export const MIN_ZOOM = 0.5;
export const MAX_ZOOM = 20;

/** Pixels de um quadro no zoom dado (px por quadro). */
export function frameToPx(frame: number, zoom: number): number {
  return frame * zoom;
}

/** Quadro (inteiro) da posição em pixels. */
export function pxToFrame(px: number, zoom: number): number {
  return Math.round(px / zoom);
}

/** Limita o zoom ao intervalo permitido. */
export function clampZoom(zoom: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));
}

/** Passo entre marcas da régua, em segundos, conforme o zoom (quanto mais longe, mais espaçado). */
function tickStepSeconds(zoom: number, fps: number): number {
  // Um segundo ocupa `zoom * fps` pixels; escolhe o menor passo com pelo menos 100 px entre marcas.
  const candidates = [1, 5, 10, 30];
  return candidates.find((step) => step * zoom * fps >= 100) ?? 30;
}

/** Marcas da régua: quadro e rótulo `M:SS`, a cada passo adequado ao zoom. */
export function rulerTicks(
  totalFrames: number,
  zoom: number,
  fps: number,
): { frame: number; label: string }[] {
  const stepFrames = tickStepSeconds(zoom, fps) * fps;
  const ticks: { frame: number; label: string }[] = [];
  for (let frame = 0; frame <= totalFrames; frame += stepFrames) {
    const seconds = Math.floor(frame / fps);
    const minutes = Math.floor(seconds / 60);
    const rest = String(seconds % 60).padStart(2, '0');
    ticks.push({ frame, label: `${String(minutes)}:${rest}` });
  }
  return ticks;
}

/** Largura de um clipe em pixels (quadros × px/quadro, arredondada). */
export function clipWidthPx(frameCount: number, zoom: number): number {
  return Math.round(frameToPx(frameCount, zoom));
}

/** Tempo `M:SS` (pt-BR) de um quadro, para leitura humana. */
export function timecode(frame: number, fps: number): string {
  const seconds = Math.floor(Math.max(0, frame) / fps);
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes)}:${String(seconds % 60).padStart(2, '0')}`;
}

/** Duração em segundos com vírgula decimal (pt-BR), a partir de quadros. */
export function secondsLabel(frames: number, fps: number): string {
  return `${(frames / fps).toFixed(1).replace('.', ',')} s`;
}

/** Maior trecho que o render fiel aceita (UI-UX §4.4). */
export const MAX_RANGE_SECONDS = 10;

/** Intervalo `[start, end]` (em quadros) arrastado na régua: ordenado, dentro da timeline e de até 10 s. */
export function selectRange(
  anchor: number,
  current: number,
  total: number,
  fps: number,
): { start: number; end: number } {
  const maxFrames = MAX_RANGE_SECONDS * fps;
  const clamp = (frame: number) => Math.min(total, Math.max(0, Math.round(frame)));
  const a = clamp(anchor);
  let b = clamp(current);
  if (Math.abs(b - a) > maxFrames) b = b > a ? a + maxFrames : a - maxFrames;
  return { start: Math.min(a, b), end: Math.max(a, b) };
}
