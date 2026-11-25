import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel: string;
  /** Texto do botão que fecha sem confirmar (padrão: Cancelar). */
  cancelLabel?: string;
  /** Desabilita o botão de confirmar (ex.: formulário inválido ou ação em andamento). */
  confirmDisabled?: boolean;
  /** Se informado, o botão de confirmar só habilita ao digitar exatamente este texto. */
  requireText?: string | undefined;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

const FOCUSABLE = 'button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])';

/**
 * Diálogo de confirmação: foco preso, Esc cancela e devolve o foco ao gatilho.
 * O corpo só existe enquanto aberto, então o texto digitado e o foco nascem e morrem com ele.
 */
export function ConfirmDialog(props: ConfirmDialogProps) {
  if (!props.open) return null;
  return <ConfirmDialogBody {...props} />;
}

function ConfirmDialogBody({
  title,
  description,
  confirmLabel,
  cancelLabel,
  confirmDisabled = false,
  requireText,
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const [typed, setTyped] = useState('');
  // O pai costuma passar uma função nova a cada render: guardá-la em ref evita refazer o efeito
  // (e com isso devolver e roubar o foco) toda vez que o pai renderiza com o diálogo aberto.
  const cancelRef = useRef(onCancel);
  useEffect(() => {
    cancelRef.current = onCancel;
  });

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    // Com texto de confirmação, o foco vai para o campo; senão, para o botão seguro (Cancelar).
    dialogRef.current?.querySelector<HTMLElement>('[data-autofocus]')?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        // Captura: este Esc é do diálogo e não deve fechar também o painel de ajuda por baixo.
        event.stopPropagation();
        cancelRef.current();
        return;
      }
      if (event.key === 'Tab' && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE),
        ).filter((element) => !element.hasAttribute('disabled'));
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!first || !last) return;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('keydown', onKey, true);
      previous?.focus();
    };
  }, []);

  const blocked = confirmDisabled || (requireText !== undefined && typed !== requireText);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-scrim p-4">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-md rounded-[var(--radius-card)] border border-border bg-surface p-5 text-text"
      >
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        <div className="mt-2 text-sm text-muted">{description}</div>
        {requireText !== undefined && (
          <label className="mt-4 block text-sm">
            <span>{t('confirm.typeToConfirm').replace('{text}', requireText)}</span>
            <input
              data-autofocus
              className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
              value={typed}
              onChange={(event) => {
                setTyped(event.target.value);
              }}
              autoComplete="off"
            />
          </label>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            data-autofocus={requireText === undefined ? true : undefined}
            onClick={onCancel}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm"
          >
            {cancelLabel ?? t('confirm.cancel')}
          </button>
          <button
            type="button"
            disabled={blocked}
            onClick={() => {
              setTyped('');
              onConfirm();
            }}
            className={`rounded-[var(--radius-control)] px-3 py-1.5 text-sm font-semibold disabled:opacity-50 ${
              danger ? 'bg-danger text-on-danger' : 'bg-accent text-on-accent'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
