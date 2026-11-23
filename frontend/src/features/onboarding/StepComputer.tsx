import { useEffect, useRef, useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

type Gpu = { vendor: 'nvidia'; name: string; vramMb: number } | { vendor: 'unknown' };
type Benchmark = {
  realtime_factor: number;
  recommendation: { resolution: string };
};

const POLL_MS = 2000;
const GIVE_UP_MS = 3 * 60 * 1000; // a medição leva segundos; o limite só evita espera infinita

/** Preenche `{nome}` nos textos do catálogo (o `t` só devolve o texto cru). */
function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => values[key] ?? '');
}

function isBenchmark(data: unknown): data is Benchmark {
  return typeof data === 'object' && data !== null && 'realtime_factor' in data;
}

/** Passo opcional "Seu computador" (F2-T07): mede o encode e sugere o perfil de render. */
export function StepComputer({ onDone }: { onDone: () => void }) {
  const [started, setStarted] = useState(false);
  const [gaveUp, setGaveUp] = useState(false);
  const [gpu, setGpu] = useState<Gpu | null>(null);
  const applyRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const bridge = (window as unknown as { autochannel?: { gpuInfo?: () => Promise<Gpu> } })
      .autochannel;
    // Fora do desktop não há ponte: a linha de GPU simplesmente não aparece.
    bridge?.gpuInfo?.().then(setGpu, () => {
      setGpu({ vendor: 'unknown' });
    });
  }, []);

  // O GET enfileira a medição quando não há resultado e responde 202 enquanto ela roda.
  const benchmark = api.useQuery(
    'get',
    '/api/v1/system/benchmark',
    {},
    {
      enabled: started,
      retry: false,
      refetchInterval: (query) => (isBenchmark(query.state.data) ? false : POLL_MS),
    },
  );
  const apply = api.useMutation('post', '/api/v1/system/benchmark/actions/apply');

  const result = isBenchmark(benchmark.data) ? benchmark.data : null;
  const measuring = started && !result && !gaveUp && !benchmark.isError;

  useEffect(() => {
    // Desiste depois de um tempo: mostra a mensagem e deixa pular o passo.
    if (!started) return;
    const timer = setTimeout(() => {
      setGaveUp(true);
    }, GIVE_UP_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [started]);

  useEffect(() => {
    // Resultado pronto: o foco vai para a ação principal, para quem usa teclado ou leitor de tela.
    if (result) applyRef.current?.focus();
  }, [result]);

  const errorText = apply.isError
    ? (problemMessage(apply.error) ?? t('onboarding.computer.error'))
    : gaveUp || benchmark.isError
      ? t('onboarding.computer.timeout')
      : null;

  return (
    <section aria-labelledby="step-computer" aria-busy={measuring} className="space-y-4">
      <h2 id="step-computer" className="text-lg font-semibold">
        {t('onboarding.computer.title')}
      </h2>
      <p className="text-sm text-muted">{t('onboarding.computer.intro')}</p>
      {gpu?.vendor === 'nvidia' && (
        <p className="text-sm">
          {fill(t('onboarding.computer.gpu'), {
            name: gpu.name,
            vram: String(Math.round(gpu.vramMb / 1024)),
          })}
        </p>
      )}
      {/* Região sempre montada: leitores de tela anunciam a mudança de texto dentro dela. */}
      <p role="status" aria-live="polite" className="text-sm">
        {measuring && t('onboarding.computer.measuring')}
        {result &&
          fill(t('onboarding.computer.result'), {
            factor: result.realtime_factor.toFixed(1).replace('.', ','),
            resolution: result.recommendation.resolution,
          })}
      </p>
      {errorText && (
        <p role="alert" className="text-sm text-danger-fg">
          {errorText}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {!result ? (
          <button
            type="button"
            onClick={() => {
              setGaveUp(false);
              setStarted(true);
            }}
            disabled={started && !gaveUp && !benchmark.isError}
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-medium text-on-accent disabled:opacity-60"
          >
            {measuring ? t('onboarding.computer.measuring') : t('onboarding.computer.measure')}
          </button>
        ) : (
          <button
            ref={applyRef}
            type="button"
            onClick={() => {
              apply.mutate({}, { onSuccess: onDone });
            }}
            disabled={apply.isPending}
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-medium text-on-accent disabled:opacity-60"
          >
            {t('onboarding.computer.apply')}
          </button>
        )}
        <button
          type="button"
          onClick={onDone}
          className="rounded-[var(--radius-control)] border border-border px-4 py-2 text-sm"
        >
          {t('onboarding.computer.skip')}
        </button>
      </div>
    </section>
  );
}
