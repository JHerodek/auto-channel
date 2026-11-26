// Regra automática de vídeo por IA (F3-T27, passo 3): quais seções viram vídeo por IA sozinhas
// (`auto_scenes`) e o interruptor do Veo automático (`auto_paid`), que gasta dinheiro e por isso
// pede confirmação ao ligar. O PUT substitui a camada global inteira: leva o que já era global
// mais as duas chaves alteradas.
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

const NAMESPACE = 'video_gen';
const SECTIONS = ['hook', 'summary', 'cta'] as const;
const SETTINGS = '/api/v1/settings/{namespace}';

interface ResolvedView {
  values?: { auto_scenes?: unknown; auto_paid?: unknown; veo?: { monthly_cap_usd?: unknown } };
}

function sectionsOf(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : [];
}

export function AutoRules() {
  const resolved = api.useQuery('get', SETTINGS, {
    params: { path: { namespace: NAMESPACE }, query: { resolved: true } },
  });
  const layer = api.useQuery('get', SETTINGS, { params: { path: { namespace: NAMESPACE } } });
  if (resolved.isPending || layer.isPending) return <Skeleton rows={2} />;
  const values = (resolved.data as ResolvedView | undefined)?.values ?? {};
  const layerValue = (layer.data as { value?: Record<string, unknown> } | undefined)?.value ?? {};
  const cap = typeof values.veo?.monthly_cap_usd === 'number' ? values.veo.monthly_cap_usd : null;
  return (
    <AutoRulesForm
      initialScenes={sectionsOf(values.auto_scenes)}
      initialPaid={values.auto_paid === true}
      layerValue={layerValue}
      cap={cap}
    />
  );
}

interface FormProps {
  initialScenes: string[];
  initialPaid: boolean;
  layerValue: Record<string, unknown>;
  cap: number | null;
}

function AutoRulesForm({ initialScenes, initialPaid, layerValue, cap }: FormProps) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [scenes, setScenes] = useState<string[]>(initialScenes);
  const [paid, setPaid] = useState(initialPaid);
  const [confirming, setConfirming] = useState(false);
  const capText =
    cap === null ? t('settings.video.auto.capUnknown') : `US$ ${cap.toFixed(2).replace('.', ',')}`;

  const save = useMutation({
    mutationFn: async () => {
      const { error } = await fetchClient.PUT(SETTINGS, {
        params: { path: { namespace: NAMESPACE } },
        body: { ...layerValue, auto_scenes: scenes, auto_paid: paid },
      });
      throwIfProblem(error);
    },
    onSuccess: async () => {
      toast.show(t('settings.video.auto.saved'), 'success');
      await queryClient.invalidateQueries({ queryKey: ['get', SETTINGS] });
    },
  });

  return (
    <section aria-labelledby="auto-rules-title" className="flex flex-col gap-3 md:max-w-xl">
      <h3 id="auto-rules-title" className="text-base font-medium">
        {t('settings.video.auto.title')}
      </h3>
      <fieldset className="flex flex-col gap-1 text-sm">
        <legend className="mb-1 text-muted">{t('settings.video.auto.scenes')}</legend>
        {SECTIONS.map((section) => (
          <label key={section} className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={scenes.includes(section)}
              onChange={(event) => {
                setScenes((current) =>
                  event.target.checked
                    ? [...current, section]
                    : current.filter((item) => item !== section),
                );
              }}
            />
            {t(`settings.video.auto.section.${section}`)}
          </label>
        ))}
      </fieldset>

      <div className="flex flex-col gap-1 text-sm">
        <label className="flex items-center gap-2 font-medium">
          <input
            type="checkbox"
            role="switch"
            checked={paid}
            onChange={(event) => {
              // Ligar gasta dinheiro: só vale depois da confirmação. Desligar é imediato.
              if (event.target.checked) setConfirming(true);
              else setPaid(false);
            }}
          />
          {t('settings.video.auto.paid')}
        </label>
        <p className="text-muted">{t('settings.video.auto.paidRisk').replace('{cap}', capText)}</p>
      </div>

      <div>
        <button
          type="button"
          disabled={save.isPending}
          onClick={() => {
            save.mutate();
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none disabled:opacity-50"
        >
          {t('settings.video.auto.save')}
        </button>
      </div>
      {save.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {problemMessage(save.error) ?? t('settings.video.auto.saveFailed')}
        </p>
      ) : null}

      <ConfirmDialog
        open={confirming}
        danger
        title={t('settings.video.auto.confirmTitle')}
        description={t('settings.video.auto.paidRisk').replace('{cap}', capText)}
        confirmLabel={t('settings.video.auto.confirmAction')}
        onConfirm={() => {
          setPaid(true);
          setConfirming(false);
        }}
        onCancel={() => {
          setConfirming(false);
        }}
      />
    </section>
  );
}
