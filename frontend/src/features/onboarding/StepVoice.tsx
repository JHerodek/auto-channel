import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

type VoiceProvider = 'edge' | 'piper';

export function StepVoice({ onDone }: { onDone: () => void }) {
  const [provider, setProvider] = useState<VoiceProvider>('edge');
  const save = api.useMutation('put', '/api/v1/settings/{namespace}');

  async function submit() {
    await save.mutateAsync({
      params: { path: { namespace: 'voice' } },
      body: { provider },
    });
    onDone();
  }

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{t('onboarding.voice.title')}</h2>
      <fieldset className="space-y-2">
        <legend className="sr-only">{t('onboarding.voice.title')}</legend>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="voice"
            value="edge"
            checked={provider === 'edge'}
            onChange={() => {
              setProvider('edge');
            }}
          />
          {t('onboarding.voice.edge')}
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="voice"
            value="piper"
            checked={provider === 'piper'}
            onChange={() => {
              setProvider('piper');
            }}
          />
          {t('onboarding.voice.piper')}
        </label>
      </fieldset>
      <p className="text-sm text-muted">{t('onboarding.voice.piperNote')}</p>
      <button
        type="button"
        onClick={() => void submit()}
        disabled={save.isPending}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg disabled:opacity-60"
      >
        {t('onboarding.next')}
      </button>
    </section>
  );
}
