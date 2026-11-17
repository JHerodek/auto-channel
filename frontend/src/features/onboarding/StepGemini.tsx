import { useState } from 'react';
import type { FormEvent } from 'react';

import { api } from '@/api/client';
import { SecretField } from '@/components/SecretField';
import { t } from '@/lib/i18n';

/** Passo 1: chave do Gemini, guardada cifrada (F0-T11). O teste de conexão chega na F1. */
export function StepGemini({
  onDone,
  vaultReady = true,
}: {
  onDone: () => void;
  vaultReady?: boolean;
}) {
  const create = api.useMutation('post', '/api/v1/credentials');
  const [saved, setSaved] = useState<string | null>(null);

  async function save(secret: string) {
    const created = await create.mutateAsync({
      body: { provider: 'gemini', kind: 'api_key', label: 'Principal', secret },
    });
    setSaved(created.last4);
  }

  function handleContinue(event: FormEvent) {
    event.preventDefault();
    onDone();
  }

  return (
    <section aria-labelledby="step-gemini" className="space-y-4">
      <h2 id="step-gemini" className="text-lg font-semibold">
        {t('onboarding.gemini.title')}
      </h2>
      <p className="text-sm text-muted">{t('onboarding.gemini.help')}</p>
      {!vaultReady && (
        <p
          role="alert"
          className="rounded-[var(--radius-control)] border border-danger p-3 text-sm"
        >
          {t('onboarding.vaultMissing')}
        </p>
      )}
      <a
        href="https://aistudio.google.com/app/apikey"
        target="_blank"
        rel="noopener noreferrer"
        className="text-sm text-accent-fg underline"
      >
        {t('onboarding.gemini.howTo')}
      </a>
      <SecretField label={t('onboarding.gemini.label')} last4={saved} onReplace={save} />
      <form onSubmit={handleContinue}>
        <button
          type="submit"
          disabled={!saved}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('onboarding.next')}
        </button>
      </form>
    </section>
  );
}
