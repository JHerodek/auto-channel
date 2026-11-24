// Envelope de fade do áudio mestre na prévia (F3-T19, passo 4). Função pura: o ganho vai de 0 a 1
// pelos fades de entrada e de saída, em quadros. Aproximação: a prévia não separa a trilha da
// narração, então o volume da trilha e o ducking só aparecem no render.

/** Ganho (0 a 1) no quadro `frame` de uma timeline de `totalFrames` quadros. */
export function fadeEnvelope(
  frame: number,
  totalFrames: number,
  fadeInFrames: number,
  fadeOutFrames: number,
): number {
  let gain = 1;
  if (fadeInFrames > 0 && frame < fadeInFrames)
    gain = Math.min(gain, Math.max(0, frame) / fadeInFrames);
  if (fadeOutFrames > 0) {
    const remaining = totalFrames - frame;
    if (remaining < fadeOutFrames) gain = Math.min(gain, Math.max(0, remaining) / fadeOutFrames);
  }
  return gain;
}
