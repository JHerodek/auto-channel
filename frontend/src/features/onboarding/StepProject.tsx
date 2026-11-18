import { zodResolver } from '@hookform/resolvers/zod';
import { useQueryClient } from '@tanstack/react-query';
import { useForm, useWatch } from 'react-hook-form';
import { useNavigate } from 'react-router-dom';
import { z } from 'zod';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const schema = z.object({
  name: z.string().trim().min(1, t('onboarding.project.nameRequired')).max(120),
  niche: z.string().trim().max(120).optional(),
});
type FormValues = z.infer<typeof schema>;

/** Slug derivado do nome, igual ao que o backend calcula (sem acento, minúsculo, hífens). */
export function deriveSlug(name: string): string {
  return name
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

/** Passo 3: primeiro projeto (canal). Ao concluir, leva à Esteira do projeto. */
export function StepProject({ onDone }: { onDone?: () => void }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const create = api.useMutation('post', '/api/v1/projects');
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: '', niche: '' },
  });
  const name = useWatch({ control: form.control, name: 'name' });
  const serverError = create.error as { title?: string } | null;

  async function onSubmit(values: FormValues) {
    const project = await create.mutateAsync({
      body: {
        name: values.name,
        niche: values.niche || null,
        language: 'pt-BR',
        timezone: 'America/Sao_Paulo',
        automation_level: 0,
      },
    });
    // O status do assistente está em cache como "incompleto": sem atualizar, o OnboardingGate
    // devolveria o usuário a /onboarding logo depois de entrar no projeto.
    await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/system/onboarding'] });
    onDone?.();
    void navigate(`/p/${project.slug}/pipeline`);
  }

  return (
    <section aria-labelledby="step-project" className="space-y-4">
      <h2 id="step-project" className="text-lg font-semibold">
        {t('onboarding.project.title')}
      </h2>
      <form onSubmit={(event) => void form.handleSubmit(onSubmit)(event)} className="space-y-3">
        <label className="block text-sm">
          <span>{t('onboarding.project.name')}</span>
          <input
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('name')}
          />
        </label>
        {form.formState.errors.name && (
          <p role="alert" className="text-sm text-danger-fg">
            {form.formState.errors.name.message}
          </p>
        )}
        <label className="block text-sm">
          <span>{t('onboarding.project.niche')}</span>
          <input
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('niche')}
          />
        </label>
        <p className="text-sm text-muted">
          {t('onboarding.project.slug')}:{' '}
          <span className="font-mono">{deriveSlug(name) || '—'}</span>
        </p>
        {serverError?.title && (
          <p role="alert" className="text-sm text-danger-fg">
            {serverError.title}
          </p>
        )}
        <button
          type="submit"
          disabled={create.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('onboarding.finish')}
        </button>
      </form>
    </section>
  );
}
