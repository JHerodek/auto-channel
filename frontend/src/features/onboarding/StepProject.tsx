import { zodResolver } from '@hookform/resolvers/zod';
import { useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { useNavigate } from 'react-router-dom';
import { z } from 'zod';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const schema = z.object({
  name: z.string().min(1).max(120),
  niche: z.string().max(120),
  language: z.literal('pt-BR'),
  timezone: z.literal('America/Sao_Paulo'),
});
type FormValues = z.infer<typeof schema>;

function slugFrom(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function StepProject() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const create = api.useMutation('post', '/api/v1/projects');
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: '', niche: '', language: 'pt-BR', timezone: 'America/Sao_Paulo' },
  });
  const name = form.watch('name');

  async function onSubmit(values: FormValues) {
    try {
      // automation_level 1 = padrão do contrato (o schema gerado exige o campo).
      const project = await create.mutateAsync({ body: { ...values, automation_level: 1 } });
      // Marca o onboarding como completo antes de navegar, para o guarda não voltar ao assistente.
      queryClient.setQueriesData<{ completed: boolean } | undefined>(
        { queryKey: ['get', '/api/v1/system/onboarding'] },
        (old) => (old ? { ...old, completed: true } : old),
      );
      // Espera o guarda processar a mudança (redirecionamentos em efeito) antes da navegação final.
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
      void navigate(`/p/${project.slug}/pipeline`);
    } catch {
      // O erro já aparece pelo `create.error` (título do problema).
    }
  }

  // Erros do servidor (problem+json) mostram o título, nunca o detalhe bruto.
  const serverTitle = (create.error as { title?: string } | null)?.title;

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{t('onboarding.project.title')}</h2>
      <form
        onSubmit={(event) => {
          void form.handleSubmit(onSubmit)(event);
        }}
        className="space-y-3"
      >
        <label className="block text-sm">
          <span>{t('onboarding.project.name')}</span>
          <input
            {...form.register('name')}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
          />
        </label>
        <p className="text-sm text-muted">
          {t('onboarding.project.slug')}: <span className="font-mono">{slugFrom(name) || '—'}</span>
        </p>
        <label className="block text-sm">
          <span>{t('onboarding.project.niche')}</span>
          <input
            {...form.register('niche')}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
          />
        </label>
        {create.isError ? (
          <p role="alert" className="text-danger">
            {serverTitle ?? t('onboarding.project.error')}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={create.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg disabled:opacity-60"
        >
          {t('onboarding.project.submit')}
        </button>
      </form>
    </section>
  );
}
