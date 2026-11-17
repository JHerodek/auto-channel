import { useState } from 'react';
import type { FormEvent } from 'react';

import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

interface SecretFieldProps {
  label: string;
  /** Últimos 4 caracteres; nunca o segredo inteiro, que o servidor não devolve. */
  last4?: string | null;
  onReplace: (value: string) => Promise<void>;
  /** Resolve com uma mensagem informativa (ex.: teste ainda não disponível) ou sem valor. */
  onTest?: () => Promise<string | undefined>;
}

/** Campo de segredo: mostra só `••••last4`. O valor digitado sai do DOM depois de salvar. */
export function SecretField({ label, last4, onReplace, onTest }: SecretFieldProps) {
  // Modo de edição explícito quando o usuário pede; sem isso, segue a presença do segredo.
  // (Derivado, não copiado no mount: o `last4` pode chegar depois da primeira renderização.)
  const [editingChoice, setEditingChoice] = useState<boolean | null>(null);
  const editing = editingChoice ?? !last4;
  const setEditing = (value: boolean) => {
    setEditingChoice(value);
  };
  const [value, setValue] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const inputId = `secret-${label.replace(/\s+/g, '-').toLowerCase()}`;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!value.trim()) return;
    setError(null);
    try {
      await onReplace(value);
      setValue('');
      setEditingChoice(null);
      setStatus(t('secret.saved'));
    } catch (failure) {
      setError(problemMessage(failure) ?? t('secret.saveError'));
    }
  }

  async function handleTest() {
    if (!onTest) return;
    setStatus(null);
    try {
      const info = await onTest();
      setStatus(info ?? t('secret.testOk'));
    } catch {
      setError(t('secret.testError'));
    }
  }

  return (
    <div className="space-y-2">
      <span className="block text-sm font-medium">{label}</span>
      {!editing && last4 ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-sm" aria-label={t('secret.masked')}>
            ••••{last4}
          </span>
          <button
            type="button"
            onClick={() => {
              setEditing(true);
            }}
            className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-sm"
          >
            {t('secret.replace')}
          </button>
          {onTest && (
            <button
              type="button"
              onClick={() => void handleTest()}
              className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-sm"
            >
              {t('secret.test')}
            </button>
          )}
        </div>
      ) : (
        <form onSubmit={(event) => void handleSubmit(event)} className="flex flex-wrap gap-2">
          <label htmlFor={inputId} className="sr-only">
            {label}
          </label>
          <input
            id={inputId}
            type="password"
            autoComplete="off"
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
            }}
            placeholder={t('secret.notConfigured')}
            className="min-w-0 flex-1 rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
          <button
            type="submit"
            className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-sm font-semibold text-white"
          >
            {t('secret.save')}
          </button>
        </form>
      )}
      <p role="status" aria-live="polite" className="text-sm text-muted">
        {error ?? status ?? ''}
      </p>
    </div>
  );
}
