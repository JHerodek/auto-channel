import { useState } from 'react';

import { StepGemini } from '@/features/onboarding/StepGemini';
import { StepProject } from '@/features/onboarding/StepProject';
import { StepVoice } from '@/features/onboarding/StepVoice';
import { Stepper } from '@/features/onboarding/Stepper';
import { t } from '@/lib/i18n';

const STEPS = [
  { key: 'gemini', label: t('onboarding.step.gemini') },
  { key: 'voice', label: t('onboarding.step.voice') },
  { key: 'project', label: t('onboarding.step.project') },
];

export function OnboardingPage() {
  const [current, setCurrent] = useState(0);
  const next = () => {
    setCurrent((value) => Math.min(value + 1, STEPS.length - 1));
  };

  return (
    <div className="max-w-2xl space-y-6">
      <h1 className="text-xl font-semibold">{t('onboarding.title')}</h1>
      <Stepper steps={STEPS} current={current} />
      {current === 0 ? <StepGemini onDone={next} /> : null}
      {current === 1 ? <StepVoice onDone={next} /> : null}
      {current === 2 ? <StepProject /> : null}
      {/* TODO(F0-T27): capítulo "Primeiros passos" do manual (ADR-018). */}
    </div>
  );
}
