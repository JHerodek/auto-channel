import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

type VoiceProvider = 'edge' | 'piper';

/** Passo 2: voz padrão. O Piper baixa o modelo sob demanda, depois (F1-T08). */
export function StepVoice({ onDone }: { onDone: () => void }) {
  const [provider, setProvider] = useState<VoiceProvider>('edge');
  const save = api.useMutation('put', '/api/v1/settings/{namespace}');

  async function handleSave() {
    await save.mutateAsync({
      params: { path: { namespace: 'voice' } },
      body: { provider },
    });
    onDone();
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
      <button
        type="button"
        onClick={() => void handleSave()}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-white"
      >
        {t('onboarding.next')}
      </button>
    </section>
  );
}
