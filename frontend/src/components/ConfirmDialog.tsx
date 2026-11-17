import { useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel: string;
  /** Se informado, o botão de confirmar só habilita ao digitar exatamente este texto. */
  requireText?: string | undefined;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Diálogo de confirmação: foco preso, Esc cancela e devolve o foco ao gatilho. */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  requireText,
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const [typed, setTyped] = useState('');

  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement as HTMLElement | null;
    dialogRef.current?.querySelector<HTMLElement>('[data-autofocus]')?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCancel();
      if (event.key === 'Tab' && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>('button, input, [tabindex="0"]'),
        ).filter((el) => !el.hasAttribute('disabled'));
        if (focusable.length === 0) return;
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
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      previous?.focus();
    };
  }, [open, onCancel]);

  if (!open) return null;
  const blocked = requireText !== undefined && typed !== requireText;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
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
            data-autofocus
            onClick={onCancel}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm"
          >
            {t('confirm.cancel')}
          </button>
          <button
            type="button"
            disabled={blocked}
            onClick={() => {
              setTyped('');
              onConfirm();
            }}
            className={`rounded-[var(--radius-control)] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50 ${
              danger ? 'bg-danger' : 'bg-accent'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
