import { useState } from 'react';

import { api } from '@/api/client';
import { SecretField } from '@/components/SecretField';
import { t } from '@/lib/i18n';

const PROVIDERS = [
  { id: 'gemini', label: 'Google Gemini' },
  { id: 'openai_compat', label: 'OpenAI compatível' },
  { id: 'pexels', label: 'Pexels' },
];

export function ProvidersPage() {
  const credentials = api.useQuery('get', '/api/v1/credentials');
  const create = api.useMutation('post', '/api/v1/credentials');
  const replace = api.useMutation('put', '/api/v1/credentials/{credential_id}');
  const test = api.useMutation('post', '/api/v1/credentials/{credential_id}/test');
  const [notice, setNotice] = useState<string | null>(null);

  async function save(provider: string, value: string) {
    const existing = credentials.data?.find((item) => item.provider === provider);
    if (existing) {
      await replace.mutateAsync({
        params: { path: { credential_id: existing.id } },
        body: { secret: value },
      });
    } else {
      await create.mutateAsync({
        body: { provider, kind: 'api_key', label: 'Principal', secret: value, scopes: [] },
      });
    }
    await credentials.refetch();
  }

  async function check(id: string) {
    const result = await test.mutateAsync({ params: { path: { credential_id: id } } });
    setNotice(
      result.status === 'unsupported' ? t('settings.providers.unsupported') : result.status,
    );
  }

  return (
    <section className="max-w-2xl space-y-4">
      <h2 className="text-lg font-semibold">{t('settings.providers.title')}</h2>
      {PROVIDERS.map((provider) => {
        const existing = credentials.data?.find((item) => item.provider === provider.id);
        return (
          <SecretField
            key={provider.id}
            label={provider.label}
            last4={existing?.last4}
            onReplace={(value) => save(provider.id, value)}
            {...(existing ? { onTest: () => check(existing.id) } : {})}
          />
        );
      })}
      <p aria-live="polite" className="text-sm text-muted">
        {notice ?? ''}
      </p>
    </section>
  );
}
