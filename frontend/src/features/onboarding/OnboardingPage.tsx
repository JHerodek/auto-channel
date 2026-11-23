import { useState } from 'react';
import { Navigate } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { StepComputer } from './StepComputer';
import { StepGemini } from './StepGemini';
import { StepProject } from './StepProject';
import { StepVoice } from './StepVoice';

const STEPS = ['gemini', 'voice', 'computer', 'project'] as const;
type Step = (typeof STEPS)[number];

/** Assistente de primeiro uso (UI-UX onboarding): 4 passos, pulando os já concluídos. */
export default function OnboardingPage() {
  const status = api.useQuery('get', '/api/v1/system/onboarding');
  const [step, setStep] = useState<Step>('gemini');

  if (status.isPending) return <p className="p-4 text-sm text-muted">{t('app.loading')}</p>;
  // No último passo o projeto acaba de ser criado e o status vira "concluído": quem leva ao projeto
  // é o próprio passo, então aqui o redirecionamento para a Visão Geral não pode disputar a rota.
  if (status.data?.completed && step !== 'project') return <Navigate to="/" replace />;

  const index = STEPS.indexOf(step);
  const advance = () => {
    const next = STEPS[index + 1];
    if (next) setStep(next);
  };

  return (
    <main className="mx-auto max-w-xl space-y-6 p-4">
      <h1 className="text-xl font-semibold">{t('onboarding.title')}</h1>
      <ol aria-label={t('onboarding.stepper')} className="flex gap-3 text-sm">
        {STEPS.map((key, position) => (
          <li
            key={key}
            aria-current={key === step ? 'step' : undefined}
            className={position <= index ? 'font-semibold text-accent-fg' : 'text-muted'}
          >
            {String(position + 1)}. {t(`onboarding.step.${key}`)}
          </li>
        ))}
      </ol>
      {step === 'gemini' && (
        <StepGemini onDone={advance} vaultReady={status.data?.vault_ready !== false} />
      )}
      {step === 'voice' && <StepVoice onDone={advance} />}
      {step === 'computer' && <StepComputer onDone={advance} />}
      {step === 'project' && <StepProject />}
    </main>
  );
}
