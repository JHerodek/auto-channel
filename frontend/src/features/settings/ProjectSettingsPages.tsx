import { useState } from 'react';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { ProjectNamespaceForm } from '@/features/settings/ProjectNamespaceForm';
import { t } from '@/lib/i18n';

/** Resolve o projeto pelo slug da URL (o seletor de projeto já mantém o slug). */
function useCurrentProject() {
  const { slug } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  return { project, loading: projects.isPending };
}

function NamespacePage({
  namespace,
  title,
  fields,
}: {
  namespace: string;
  title: string;
  fields: Parameters<typeof ProjectNamespaceForm>[0]['fields'];
}) {
  const { project, loading } = useCurrentProject();
  if (loading) return null;
  if (!project) return <p role="alert">{t('projects.notFound')}</p>;
  return (
    <ProjectNamespaceForm
      projectId={project.id}
      namespace={namespace}
      title={title}
      fields={fields}
    />
  );
}

export function ProjectVoicePage() {
  return (
    <NamespacePage
      namespace="voice"
      title={t('settings.project.voice')}
      fields={[
        { name: 'provider', label: 'Motor de voz', kind: 'select', options: ['edge', 'piper'] },
        { name: 'voice', label: 'Voz', kind: 'text' },
        { name: 'speed', label: 'Velocidade', kind: 'number' },
      ]}
    />
  );
}

export function ProjectAiPage() {
  return (
    <NamespacePage
      namespace="ai"
      title={t('settings.project.ai')}
      fields={[
        {
          name: 'provider',
          label: 'Provedor',
          kind: 'select',
          options: ['gemini', 'openai_compat'],
        },
        { name: 'model', label: 'Modelo', kind: 'text' },
        { name: 'temperature', label: 'Temperatura', kind: 'number' },
      ]}
    />
  );
}

export function ProjectVideoPage() {
  return (
    <NamespacePage
      namespace="video"
      title={t('settings.project.video')}
      fields={[
        { name: 'fps', label: 'Quadros por segundo', kind: 'number' },
        { name: 'resolution', label: 'Resolução', kind: 'select', options: ['720p', '1080p'] },
      ]}
    />
  );
}

export function ProjectSchedulePage() {
  return (
    <NamespacePage
      namespace="schedule"
      title={t('settings.project.schedule')}
      fields={[{ name: 'timezone', label: 'Fuso horário', kind: 'text' }]}
    />
  );
}

/** Dados do projeto (não são herdados): nome, nicho, idioma e fuso, via PATCH. */
export function ProjectGeneralPage() {
  const { project, loading } = useCurrentProject();
  const save = api.useMutation('patch', '/api/v1/projects/{project_id}');
  const [draft, setDraft] = useState<{ name?: string; niche?: string; timezone?: string } | null>(
    null,
  );
  const [status, setStatus] = useState('');
  if (loading) return null;
  if (!project) return <p role="alert">{t('projects.notFound')}</p>;
  const values = {
    name: project.name,
    niche: project.niche ?? '',
    timezone: project.timezone,
    ...draft,
  };

  return (
    <form
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void save
          .mutateAsync({ params: { path: { project_id: project.id } }, body: values })
          .then(() => {
            setStatus(t('settings.saved'));
            setDraft(null);
          });
      }}
    >
      <h2 className="text-lg font-semibold">{t('settings.project.general')}</h2>
      <label className="block text-sm">
        <span>{t('onboarding.project.name')}</span>
        <input
          value={values.name}
          onChange={(event) => {
            setDraft({ ...draft, name: event.target.value });
          }}
          className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
        />
      </label>
      <label className="block text-sm">
        <span>{t('onboarding.project.niche')}</span>
        <input
          value={values.niche}
          onChange={(event) => {
            setDraft({ ...draft, niche: event.target.value });
          }}
          className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
        />
      </label>
      <label className="block text-sm">
        <span>Fuso horário</span>
        <input
          value={values.timezone}
          onChange={(event) => {
            setDraft({ ...draft, timezone: event.target.value });
          }}
          className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
        />
      </label>
      <button
        type="submit"
        disabled={save.isPending}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg disabled:opacity-60"
      >
        {t('onboarding.save')}
      </button>
      <p aria-live="polite" className="text-sm text-muted">
        {status}
      </p>
    </form>
  );
}
