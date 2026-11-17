import { useState } from 'react';
import type { FormEvent } from 'react';

import { t } from '@/lib/i18n';

export interface SecretFieldProps {
  label: string;
  /** Últimos 4 caracteres do segredo salvo; ausente = não configurado. Nunca o valor. */
  last4?: string | undefined;
  onReplace: (value: string) => Promise<void>;
  onTest?: (() => Promise<void>) | undefined;
}

/** Campo de segredo: mostra só `••••last4`; o valor digitado some depois de salvo. */
export function SecretField({ label, last4, onReplace, onTest }: SecretFieldProps) {
  // Edição é pedida pelo usuário; sem segredo salvo, o formulário aparece sempre.
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const showForm = editing || (!last4 && !saved);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!value) return;
    setBusy(true);
    try {
      await onReplace(value);
      setValue('');
      setSaved(true);
      setEditing(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 rounded-[var(--radius-card)] border border-border bg-surface p-4">
      <p className="font-medium">{label}</p>
      {!showForm && last4 ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-muted">••••{last4}</span>
          <button
            type="button"
            onClick={() => {
              setEditing(true);
            }}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1"
          >
            {t('secret.replace')}
          </button>
          {onTest ? (
            <button
              type="button"
              onClick={() => void onTest()}
              className="rounded-[var(--radius-control)] border border-border px-3 py-1"
            >
              {t('secret.test')}
            </button>
          ) : null}
        </div>
      ) : showForm ? (
        <form
          onSubmit={(event) => void submit(event)}
          className="flex flex-wrap items-center gap-2"
        >
          {!last4 ? <span className="text-muted">{t('secret.notConfigured')}</span> : null}
          <label className="sr-only" htmlFor={`secret-${label}`}>
            {label}
          </label>
          <input
            id={`secret-${label}`}
            type="password"
            autoComplete="off"
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
            }}
            className="min-w-0 flex-1 rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
          <button
            type="submit"
            disabled={!value || busy}
            className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-bg disabled:opacity-60"
          >
            {t('secret.save')}
          </button>
        </form>
      ) : (
        // Salvo sem máscara ainda (a tela recarrega do servidor e mostra ••••last4).
        <p className="text-muted">{t('secret.saved')}</p>
      )}
    </div>
  );
}
