// Bloco hachurado sobre a junção (F3-T18, passo 3): padrão E rótulo ("Fade 0,5 s"), nunca só
// cor. Ocupa metade da duração de cada lado da junção, que é o que a transição consome.

import { frameToPx, secondsLabel } from '../timelineMath';
import { transitionKindLabel } from './kinds';

interface TransitionBlockProps {
  /** Quadro da junção (início do clipe da direita). */
  frame: number;
  frames: number;
  fps: number;
  zoom: number;
  kind: string;
}

const HATCH = 'repeating-linear-gradient(135deg, var(--accent) 0 2px, transparent 2px 7px)';

export function TransitionBlock({ frame, frames, fps, zoom, kind }: TransitionBlockProps) {
  const width = Math.max(frameToPx(frames, zoom), 2);
  const label = `${transitionKindLabel(kind)} ${secondsLabel(frames, fps)}`;
  return (
    <div
      data-testid="transition-block"
      title={label}
      className="pointer-events-none absolute top-1 bottom-1 z-[5] flex items-end justify-center overflow-hidden rounded-sm border border-accent"
      style={{
        left: frameToPx(frame, zoom) - width / 2,
        width,
        backgroundImage: HATCH,
      }}
    >
      <span className="mb-0.5 truncate rounded bg-surface px-1 text-[10px] leading-4 text-text">
        {label}
      </span>
    </div>
  );
}
