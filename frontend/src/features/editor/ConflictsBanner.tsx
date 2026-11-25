// Faixa de conflitos do último rebase (F3-T20, passo 4): edições que não couberam no render novo.
// Cada item tem texto (não só cor) e ações: "Ir para o clipe" (quando há clipe) e "Aplicar mesmo
// assim" (só para aparo, que é refeito até o limite do clipe). "Descartar avisos" limpa a lista.
import { Button } from '@/components/Button';
import { t } from '@/lib/i18n';

import type { TimelineConflict } from './types';

const KNOWN = new Set([
  'scene_removed',
  'transition_orphan',
  'trim_clamped',
  'clip_missing',
  'scene_locked_changed',
]);

/** Texto do conflito; código desconhecido cai numa frase genérica. */
export function conflictText(conflict: TimelineConflict): string {
  return KNOWN.has(conflict.code)
    ? t(`editor.conflict.${conflict.code}`)
    : t('editor.conflict.generic');
}

interface ConflictsBannerProps {
  conflicts: TimelineConflict[];
  onDismiss: () => void;
  onApply: (index: number) => void;
  onGoTo: (clipId: string) => void;
  busy?: boolean;
  /** Chamado ao descartar: leva o foco a um lugar que continua na tela (o botão some junto). */
  onDismissFocus?: () => void;
}

export function ConflictsBanner({
  conflicts,
  onDismiss,
  onApply,
  onGoTo,
  busy = false,
  onDismissFocus,
}: ConflictsBannerProps) {
  if (conflicts.length === 0) return null;
  return (
    <section
      role="alert"
      aria-labelledby="conflicts-title"
      className="flex flex-col gap-2 rounded-md border border-border bg-surface-2 p-3 text-sm"
    >
      <h3 id="conflicts-title" className="font-medium">
        <span aria-hidden="true">⚠ </span>
        {conflicts.length}{' '}
        {conflicts.length === 1 ? t('editor.conflict.one') : t('editor.conflict.many')}
      </h3>
      <ul className="flex flex-col gap-2">
        {conflicts.map((conflict, index) => (
          <li
            key={`${conflict.code}-${String(index)}`}
            className="flex flex-wrap items-center gap-2"
          >
            <span className="mr-auto">{conflictText(conflict)}</span>
            {conflict.clip !== undefined ? (
              <Button
                disabled={busy}
                onClick={() => {
                  onGoTo(conflict.clip ?? '');
                }}
              >
                {t('editor.conflict.goTo')}
              </Button>
            ) : null}
            {conflict.code === 'trim_clamped' ? (
              <Button
                disabled={busy}
                onClick={() => {
                  onApply(index);
                }}
              >
                {t('editor.conflict.applyAnyway')}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <div>
        <Button
          disabled={busy}
          onClick={() => {
            // Foco primeiro: depois que a lista some, o botão não existe mais.
            onDismissFocus?.();
            onDismiss();
          }}
        >
          {t('editor.conflict.dismiss')}
        </Button>
      </div>
    </section>
  );
}
