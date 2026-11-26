import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

const SERIES_PATH = '/api/v1/projects/{project_id}/series';
const SERIES_ITEM_PATH = '/api/v1/projects/{project_id}/series/{series_id}';
const PLAYLIST_URL = 'https://www.youtube.com/playlist?list=';

/**
 * Séries do projeto (rota /p/:slug/series): criar, renomear, alternar `auto_playlist` e abrir a
 * playlist do YouTube criada pelo job `publish.playlist` (F3-T08).
 */
export default function SeriesPage() {
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const series = api.useQuery(
    'get',
    SERIES_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const create = api.useMutation('post', SERIES_PATH, {
    onSuccess: () => {
      setName('');
      setDescription('');
      void queryClient.invalidateQueries({ queryKey: ['get', SERIES_PATH] });
    },
  });
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');

  if (projects.isError || series.isError) {
    return <QueryError message={t('series.loadFailed')} onRetry={() => void series.refetch()} />;
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed === '') return;
    create.mutate({
      params: { path: { project_id: projectId } },
      body: {
        name: trimmed,
        description,
        position: series.data?.length ?? 0,
        auto_playlist: false,
      },
    });
  }

  return (
    <section className="space-y-6 p-4" aria-labelledby="series-title">
      <h1 id="series-title" className="text-2xl font-semibold">
        {t('series.title')}
      </h1>

      <form onSubmit={submit} className="flex flex-col gap-2 md:flex-row md:items-end">
        <label className="flex flex-1 flex-col gap-1 text-sm text-muted">
          {t('series.name')}
          <input
            type="text"
            value={name}
            required
            onChange={(event) => {
              setName(event.target.value);
            }}
            className="rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <label className="flex flex-1 flex-col gap-1 text-sm text-muted">
          {t('series.description')}
          <input
            type="text"
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
            }}
            className="rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <button type="submit" disabled={create.isPending || name.trim() === ''}>
          {t('series.create')}
        </button>
      </form>
      {create.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('series.createFailed')}
        </p>
      ) : null}

      {series.data === undefined ? (
        <p className="text-muted">{t('series.loading')}</p>
      ) : series.data.length === 0 ? (
        <EmptyState title={t('series.empty.title')} description={t('series.empty.description')} />
      ) : (
        <ul className="flex flex-col gap-2">
          {series.data.map((item) => (
            <li key={item.id}>
              <SeriesItem projectId={projectId} item={item} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

type SeriesView = components['schemas']['SeriesOut'];

function SeriesItem({ projectId, item }: { projectId: string; item: SeriesView }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(item.name);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['get', SERIES_PATH] });
  const update = api.useMutation('patch', SERIES_ITEM_PATH, {
    onSuccess: () => void invalidate(),
  });
  const params = { path: { project_id: projectId, series_id: item.id } };
  const trimmed = name.trim();

  function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (trimmed === '' || trimmed === item.name) return;
    update.mutate({ params, body: { name: trimmed } });
  }

  return (
    <article className="flex flex-col gap-3 rounded-md border border-border bg-surface p-3">
      <h2 className="font-medium">{item.name}</h2>
      <form onSubmit={rename} className="flex flex-col gap-2 md:flex-row md:items-end">
        <label className="flex flex-1 flex-col gap-1 text-sm text-muted">
          {t('series.rename')}
          <input
            type="text"
            value={name}
            required
            maxLength={120}
            onChange={(event) => {
              setName(event.target.value);
            }}
            className="rounded-md border border-border bg-bg px-3 py-2 text-text"
          />
        </label>
        <button
          type="submit"
          disabled={update.isPending || trimmed === '' || trimmed === item.name}
        >
          {t('series.save')}
        </button>
      </form>
      {item.description ? <p className="text-sm text-muted">{item.description}</p> : null}

      <label className="flex items-center gap-2 text-sm text-text">
        <input
          type="checkbox"
          checked={item.auto_playlist}
          disabled={update.isPending}
          onChange={(event) => {
            update.mutate({ params, body: { auto_playlist: event.target.checked } });
          }}
        />
        {t('series.autoPlaylist')}
      </label>

      {item.youtube_playlist_id ? (
        <a
          href={`${PLAYLIST_URL}${encodeURIComponent(item.youtube_playlist_id)}`}
          target="_blank"
          rel="noopener noreferrer"
          className="text-sm underline"
        >
          {t('series.openPlaylist')}
        </a>
      ) : item.auto_playlist ? (
        <p className="text-sm text-muted">{t('series.playlistPending')}</p>
      ) : null}

      {update.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('series.updateFailed')}
        </p>
      ) : null}
    </article>
  );
}
