// Seletor de transição da junção (F3-T18, passo 2): tipo, duração em quadros (15 por padrão;
// máximo metade do menor clipe, validado aqui com a mesma mensagem do servidor) e aviso dos
// quadros consumidos. Envia `set_transition`.
import { useState } from 'react';

import { t } from '@/lib/i18n';

import { transitionReason } from '../ops';
import { secondsLabel } from '../timelineMath';
import type { TimelineClip, TimelineTransition } from '../types';
import {
  consumedPerSide,
  defaultTransitionFrames,
  transitionKindLabel,
  type TransitionKind,
  useTransitionKinds,
} from './kinds';

interface TransitionPickerProps {
  from: TimelineClip;
  to: TimelineClip;
  fromIndex: number;
  fps: number;
  current: TimelineTransition | null;
  onApply: (kind: TransitionKind, frames: number) => void;
  onClose: () => void;
}

export function TransitionPicker(props: TransitionPickerProps) {
  // a chave por junção reinicia os campos quando outra junção é aberta
  return <PickerBody key={`${props.from.id}:${props.to.id}`} {...props} />;
}

function PickerBody({
  from,
  to,
  fromIndex,
  fps,
  current,
  onApply,
  onClose,
}: TransitionPickerProps) {
  const kinds = useTransitionKinds();
  const known = kinds.find((item) => item === current?.kind);
  const [kind, setKind] = useState<TransitionKind>(known ?? 'fade');
  const [frames, setFrames] = useState(
    String(current?.frame_count ?? defaultTransitionFrames(fps)),
  );
  const count = Math.round(Number(frames));
  const removing = kind === 'none';
  const reason = removing ? null : transitionReason(from, to, count, fps);
  const consumed = !removing && reason === null ? consumedPerSide(count) : 0;
  return (
    <section
      aria-label={t('editor.transition.picker')}
      className="flex flex-col gap-3 rounded-md border border-border p-3 text-sm"
    >
      <h3 className="font-medium">
        {t('editor.transition.picker')}: {t('editor.clip.label')} {fromIndex + 1}{' '}
        {t('editor.transition.and')} {fromIndex + 2}
      </h3>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          {t('editor.inspector.transitionKind')}
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.target.value);
            }}
            className="rounded-md border border-border bg-bg px-2 py-1 text-text"
          >
            {kinds.map((item) => (
              <option key={item} value={item}>
                {transitionKindLabel(item)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          {t('editor.inspector.transitionFrames')}
          <input
            type="number"
            min={1}
            step={1}
            disabled={removing}
            value={frames}
            onChange={(event) => {
              setFrames(event.target.value);
            }}
            className="w-24 rounded-md border border-border bg-bg px-2 py-1 text-text disabled:opacity-50"
          />
        </label>
        <button
          type="button"
          disabled={reason !== null}
          title={reason ?? undefined}
          onClick={() => {
            onApply(kind, count);
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-50"
        >
          {removing ? t('editor.transition.remove') : t('editor.inspector.applyTransition')}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        >
          {t('editor.transition.close')}
        </button>
      </div>
      {reason !== null ? (
        <p role="alert" className="text-danger-fg">
          {reason}
        </p>
      ) : null}
      {consumed > 0 ? (
        <p className="text-warning-fg" data-testid="transition-consumed">
          {t('editor.transition.consumed')
            .replace('{frames}', String(consumed))
            .replace('{seconds}', secondsLabel(consumed, fps))}
        </p>
      ) : null}
    </section>
  );
}
