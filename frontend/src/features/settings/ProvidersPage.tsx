import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api, fetchClient } from '@/api/client';
import { SecretField } from '@/components/SecretField';
import { t } from '@/lib/i18n';
import { throwIfProblem } from '@/lib/problem';

const PROVIDERS = [
  { id: 'gemini', label: 'Gemini (Google)' },
  { id: 'openai_compat', label: 'OpenAI compatível' },
  { id: 'pexels', label: 'Pexels (imagens)' },
] as const;

/** Provedores e chaves globais: uma `SecretField` por provedor, sem nunca mostrar o segredo. */
export default function ProvidersPage() {
  const queryClient = useQueryClient();
  const credentials = api.useQuery('get', '/api/v1/credentials');
  const list = credentials.data ?? [];

  const save = useMutation({
    mutationFn: async ({
      provider,
      existingId,
      secret,
    }: {
      provider: string;
      existingId?: string | undefined;
      secret: string;
    }) => {
      if (existingId) {
        const { error } = await fetchClient.PUT('/api/v1/credentials/{credential_id}', {
          params: { path: { credential_id: existingId } },
          body: { secret },
        });
        throwIfProblem(error);
        return;
      }
      const { error } = await fetchClient.POST('/api/v1/credentials', {
        body: { provider, kind: 'api_key', label: 'Principal', secret },
      });
      throwIfProblem(error);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/credentials'] }),
  });

  return (
    <section className="max-w-xl space-y-6">
      <h2 className="text-lg font-semibold">{t('settings.providers.title')}</h2>
      {PROVIDERS.map((provider) => {
        const existing = list.find((item) => item.provider === provider.id);
        return (
          <SecretField
            key={provider.id}
            label={provider.label}
            last4={existing?.last4 ?? null}
            onReplace={async (secret) => {
              await save.mutateAsync({ provider: provider.id, existingId: existing?.id, secret });
            }}
            onTest={async () => {
              if (!existing) throw new Error('sem credencial');
              const { data, error } = await fetchClient.POST(
                '/api/v1/credentials/{credential_id}/test',
                {
                  params: { path: { credential_id: existing.id } },
                },
              );
              throwIfProblem(error);
              return data?.status === 'unsupported' ? t('settings.testUnsupported') : undefined;
            }}
          />
        );
      })}
    </section>
  );
}
