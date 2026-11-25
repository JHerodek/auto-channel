import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { NavLink, useParams } from 'react-router-dom';

import { api, fetchClient } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { ConnectedAccounts } from '@/features/publishing/ConnectedAccounts';
import { RevenueSettingsForm } from '@/features/settings/RevenueSettingsForm';
import { ProjectNamespaceForm } from '@/features/settings/ProjectNamespaceForm';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

/** Configurações de um projeto: dados gerais (PATCH) e seções herdáveis (F0-T18b). */
export default function ProjectSettingsPage({ section }: { section: string }) {
  const { slug = '' } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);

  if (projects.isError) {
    return (
      <QueryError
        message={problemMessage(projects.error) ?? t('settings.loadError')}
        onRetry={() => void projects.refetch()}
      />
    );
  }
  if (projects.isPending) return <p className="text-sm text-muted">{t('app.loading')}</p>;
  if (!project) return <QueryError message={t('settings.project.notFound')} />;
  return (
    <div className="space-y-4">
      <nav aria-label={t('settings.project.nav')} className="flex flex-wrap gap-3 text-sm">
        {PROJECT_SECTION_LINKS.map((key) => (
          <NavLink
            key={key}
            to={`/p/${project.slug}/settings/${key}`}
            className={({ isActive }) =>
              `rounded-[var(--radius-control)] px-2 py-1 focus-visible:outline focus-visible:outline-2 ${
                isActive
                  ? 'bg-surface-2 font-semibold text-accent-fg'
                  : 'text-muted hover:text-text'
              }`
            }
          >
            {t(`settings.project.${key}`)}
          </NavLink>
        ))}
      </nav>
      {section === 'general' ? (
        <GeneralForm projectId={project.id} name={project.name} niche={project.niche ?? ''} />
      ) : section === 'accounts' ? (
        <ConnectedAccounts projectId={project.id} />
      ) : section === 'revenue' ? (
        <RevenueSettingsForm projectId={project.id} />
      ) : (
        <ProjectNamespaceForm
          projectId={project.id}
          namespace={section}
          title={t(`settings.project.${section}`)}
        />
      )}
    </div>
  );
}

const PROJECT_SECTION_LINKS = [
  'general',
  'voice',
  'ai',
  'video',
  'schedule',
  'accounts',
  'revenue',
] as const;

function GeneralForm({
  projectId,
  name,
  niche,
}: {
  projectId: string;
  name: string;
  niche: string;
}) {
  const queryClient = useQueryClient();
  const [draftName, setDraftName] = useState(name);
  const [draftNiche, setDraftNiche] = useState(niche);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);
  const save = useMutation({
    mutationFn: async () => {
      const { error } = await fetchClient.PATCH('/api/v1/projects/{project_id}', {
        params: { path: { project_id: projectId } },
        body: { name: draftName, niche: draftNiche || null },
      });
      throwIfProblem(error);
    },
    onSuccess: async () => {
      setFeedback({ kind: 'ok', text: t('settings.saved') });
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/projects'] });
    },
    onError: (error: unknown) => {
      setFeedback({ kind: 'error', text: problemMessage(error) ?? t('settings.saveError') });
    },
  });

  return (
    <form
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        setFeedback(null);
        save.mutate();
      }}
    >
      <h1 className="text-lg font-semibold">{t('settings.project.general')}</h1>
      <label className="block text-sm">
        <span>{t('onboarding.project.name')}</span>
        <input
          value={draftName}
          onChange={(event) => {
            setDraftName(event.target.value);
          }}
          className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
        />
      </label>
      <label className="block text-sm">
        <span>{t('onboarding.project.niche')}</span>
        <input
          value={draftNiche}
          onChange={(event) => {
            setDraftNiche(event.target.value);
          }}
          className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
        />
      </label>
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('settings.save')}
        </button>
        <p
          role={feedback?.kind === 'error' ? 'alert' : 'status'}
          aria-live="polite"
          className={`text-sm ${feedback?.kind === 'error' ? 'text-danger-fg' : 'text-muted'}`}
        >
          {feedback?.text}
        </p>
      </div>
    </form>
  );
}
