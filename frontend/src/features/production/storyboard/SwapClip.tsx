import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { isTerminal, readCandidates, useJob } from './job';

const SEARCH_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/scenes/{scene_id}/actions/search';
const PICK_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/scenes/{scene_id}/actions/pick';
const STORYBOARD_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/storyboard';

interface SwapClipProps {
  projectId: string;
  productionId: string;
  sceneId: string;
}

/** Trocar o clipe de uma cena: busca no provedor (em job), escolha de um candidato, e refresh. */
export function SwapClip({ projectId, productionId, sceneId }: SwapClipProps) {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState('');
  const [searchJobId, setSearchJobId] = useState<string | null>(null);
  const [pickJobId, setPickJobId] = useState<string | null>(null);
  const [submittedQuery, setSubmittedQuery] = useState('');

  const search = api.useMutation('post', SEARCH_PATH);
  const pick = api.useMutation('post', PICK_PATH);
  const searchJob = useJob(searchJobId);
  const pickJob = useJob(pickJobId);

  const candidates = isTerminal(searchJob.data?.status)
    ? readCandidates(searchJob.data?.result)
    : [];
  const searching = searchJobId !== null && !isTerminal(searchJob.data?.status);
  const searchStatus = searchJob.data?.status;
  const searchFailed =
    searchStatus === 'failed' || searchStatus === 'dead' || searchStatus === 'cancelled';
  const picking = pickJobId !== null && !isTerminal(pickJob.data?.status);

  const pickStatus = pickJob.data?.status;
  useEffect(() => {
    if (pickStatus === 'succeeded') {
      void queryClient.invalidateQueries({ queryKey: ['get', STORYBOARD_PATH] });
    }
  }, [pickStatus, queryClient]);

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const term = query.trim();
    if (term === '') return;
    setSubmittedQuery(term);
    setPickJobId(null);
    const accepted = await search.mutateAsync({
      params: { path: { project_id: projectId, production_id: productionId, scene_id: sceneId } },
      body: { query: term },
    });
    setSearchJobId(accepted.job_id);
  }

  async function handlePick(externalId: string) {
    const accepted = await pick.mutateAsync({
      params: { path: { project_id: projectId, production_id: productionId, scene_id: sceneId } },
      body: { query: submittedQuery, external_id: externalId },
    });
    setPickJobId(accepted.job_id);
  }

  return (
    <section aria-label={t('storyboard.swap.label')} className="flex flex-col gap-3">
      <form onSubmit={(event) => void handleSearch(event)} className="flex gap-2">
        <label className="flex-1">
          <span className="sr-only">{t('storyboard.swap.query')}</span>
          <input
            type="text"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
            }}
            placeholder={t('storyboard.swap.placeholder')}
            className="w-full rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <button type="submit" disabled={query.trim() === '' || searching}>
          {t('storyboard.swap.search')}
        </button>
      </form>

      {searching ? <p role="status">{t('storyboard.swap.searching')}</p> : null}
      {picking ? <p role="status">{t('storyboard.swap.applying')}</p> : null}

      {searchFailed ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('storyboard.swap.failed')}
        </p>
      ) : null}
      {searchStatus === 'succeeded' && candidates.length === 0 ? (
        <p>{t('storyboard.swap.noResults')}</p>
      ) : null}

      {candidates.length > 0 ? (
        <ul className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {candidates.map((candidate) => (
            <li key={candidate.external_id} className="flex flex-col gap-1">
              {candidate.preview_url !== '' ? (
                <img
                  src={candidate.preview_url}
                  alt={`${t('storyboard.swap.preview')}: ${candidate.author}`}
                  loading="lazy"
                  className="aspect-video w-full rounded-md bg-surface object-cover"
                />
              ) : (
                <div className="aspect-video w-full rounded-md bg-surface" />
              )}
              <span className="text-xs text-muted">
                {candidate.author} · {candidate.duration_s.toFixed(1)} s
              </span>
              <button type="button" onClick={() => void handlePick(candidate.external_id)}>
                {t('storyboard.swap.use')}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
