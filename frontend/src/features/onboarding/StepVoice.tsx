import { useState } from 'react';

import { fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

type VoiceProvider = 'edge' | 'piper';

/** Passo 2: voz padrão. O Piper baixa o modelo sob demanda, depois (F1-T08). */
export function StepVoice({ onDone }: { onDone: () => void }) {
  const [provider, setProvider] = useState<VoiceProvider>('edge');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    setBusy(true);
    setError(null);
    try {
      const { error: problem } = await fetchClient.PUT('/api/v1/settings/{namespace}', {
        params: { path: { namespace: 'voice' } },
        body: { provider },
      });
      throwIfProblem(problem);
      onDone();
    } catch (failure) {
      // Só avança se a voz foi gravada; o usuário vê a causa em vez de um botão que não responde.
      setError(problemMessage(failure) ?? t('onboarding.voice.error'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="step-voice" className="space-y-4">
      <h2 id="step-voice" className="text-lg font-semibold">
        {t('onboarding.voice.title')}
      </h2>
      <fieldset className="space-y-2">
        <legend className="sr-only">{t('onboarding.voice.title')}</legend>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="radio"
            name="voice"
            value="edge"
            checked={provider === 'edge'}
            onChange={() => {
              setProvider('edge');
            }}
          />
          <span>{t('onboarding.voice.edge')}</span>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="radio"
            name="voice"
            value="piper"
            checked={provider === 'piper'}
            onChange={() => {
              setProvider('piper');
            }}
          />
          <span>
            {t('onboarding.voice.piper')}
            <span className="block text-muted">{t('onboarding.voice.piperHelp')}</span>
          </span>
        </label>
      </fieldset>
      {error && (
        <p role="alert" className="text-sm text-danger-fg">
          {error}
        </p>
      )}
      <button
        type="button"
        disabled={busy}
        onClick={() => void handleSave()}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
      >
        {t('onboarding.next')}
      </button>
    </section>
  );
}
