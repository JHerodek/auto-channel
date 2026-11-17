import { t } from '@/lib/i18n';

export interface StepInfo {
  key: string;
  label: string;
}

/** Indicador de passos acessível: o passo atual tem `aria-current="step"`. */
export function Stepper({ steps, current }: { steps: StepInfo[]; current: number }) {
  return (
    <ol aria-label={t('onboarding.steps')} className="flex flex-wrap gap-2">
      {steps.map((step, index) => (
        <li
          key={step.key}
          aria-current={index === current ? 'step' : undefined}
          className={`rounded-[var(--radius-control)] border px-3 py-1 text-sm ${
            index === current ? 'border-accent font-semibold text-text' : 'border-border text-muted'
          }`}
        >
          {index + 1}. {step.label}
        </li>
      ))}
    </ol>
  );
}
