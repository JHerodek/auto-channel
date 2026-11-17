import { useState } from 'react';
import type { FormEvent } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

export function StepGemini({ onDone }: { onDone: () => void }) {
  const [secret, setSecret] = useState('');
  const [last4, setLast4] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const save = api.useMutation('post', '/api/v1/credentials');

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(false);
    try {
      const credential = await save.mutateAsync({
        body: { provider: 'gemini', kind: 'api_key', label: 'Principal', secret, scopes: [] },
      });
      // Limpa o campo: o segredo não fica no estado nem no DOM depois de salvo.
      setSecret('');
      setLast4(credential.last4);
    } catch {
      setError(true);
    }
  }

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{t('onboarding.gemini.title')}</h2>
      <p className="text-muted">{t('onboarding.gemini.hint')}</p>
      <a
        href="https://aistudio.google.com/app/apikey"
        target="_blank"
        rel="noopener noreferrer"
        className="text-accent underline"
      >
        {t('onboarding.gemini.howTo')}
      </a>
      {last4 ? (
        <div className="space-y-3">
          <p>
            {t('onboarding.gemini.saved')}: <span className="font-mono">••••{last4}</span>
          </p>
          <button
            type="button"
            onClick={onDone}
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg"
          >
            {t('onboarding.next')}
          </button>
        </div>
      ) : (
        <form onSubmit={(event) => void submit(event)} className="space-y-3">
          <label className="block text-sm">
            <span>{t('onboarding.gemini.field')}</span>
            <input
              type="password"
              autoComplete="off"
              value={secret}
              onChange={(event) => {
                setSecret(event.target.value);
              }}
              className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
            />
          </label>
          {error ? (
            <p role="alert" className="text-danger">
              {t('onboarding.gemini.error')}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={secret.length === 0 || save.isPending}
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg disabled:opacity-60"
          >
            {t('onboarding.save')}
          </button>
        </form>
      )}
      {/* TODO(F1-T01): testar a chave com o adaptador do Gemini. */}
    </section>
  );
}
