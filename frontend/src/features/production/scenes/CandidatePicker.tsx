import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import { apiRequest } from '@/api/pending';
import type { JobAccepted } from './api';
import { scenesKey } from './api';
import { t } from '@/lib/i18n';

import { isTerminal, readCandidates, useJob } from '../storyboard/job';
import type { ClipCandidate } from '../storyboard/job';

const PREVIEW_MS = 3000;

interface CandidatePickerProps {
  projectId: string;
  productionId: string;
  sceneId: string;
  initialQuery: string;
  /** Chamado quando o clipe escolhido foi aplicado à cena. */
  onPicked?: () => void;
}

/** Preview de 3 s do candidato ao focar; a atribuição de autoria fica sempre visível. */
function CandidateCard({
  candidate,
  onUse,
  disabled,
}: {
  candidate: ClipCandidate;
  onUse: () => void;
  disabled: boolean;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const timer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  function preview() {
    const element = video.current;
    if (!element) return;
    if (timer.current !== null) window.clearTimeout(timer.current);
    element.currentTime = 0;
    void element.play().catch(() => undefined);
    timer.current = window.setTimeout(() => {
      element.pause();
      timer.current = null;
    }, PREVIEW_MS);
  }

  return (
    <li className="flex flex-col gap-1 rounded-md border border-border p-2">
      <video
        ref={video}
        src={candidate.preview_url}
        muted
        preload="metadata"
        aria-label={t('scenes.picker.previewLabel')}
        onFocus={preview}
        onMouseEnter={preview}
        tabIndex={-1}
        className="aspect-video w-full rounded bg-surface-2 object-cover"
      />
      <p className="text-xs text-muted">
        {t('scenes.picker.by')
          .replace('{author}', candidate.author)
          .replace('{license}', candidate.license)}
      </p>
      <button
        type="button"
        disabled={disabled}
        aria-label={t('scenes.picker.useAria').replace('{author}', candidate.author)}
        onFocus={preview}
        onClick={onUse}
        className="rounded-md border border-border px-2 py-1 text-sm text-text hover:bg-surface-2"
      >
        {t('scenes.picker.use')}
      </button>
    </li>
  );
}

/** Busca de clipes do stock para uma cena e escolha de um candidato (reusa os jobs da F1-T14). */
export function CandidatePicker({
  projectId,
  productionId,
  sceneId,
  initialQuery,
  onPicked,
}: CandidatePickerProps) {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState(initialQuery);
  const [submitted, setSubmitted] = useState('');
  const [searchJobId, setSearchJobId] = useState<string | null>(null);
  const [pickJobId, setPickJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const searchJob = useJob(searchJobId);
  const pickJob = useJob(pickJobId);

  const searchStatus = searchJob.data?.status;
  const candidates = isTerminal(searchStatus) ? readCandidates(searchJob.data?.result) : [];
  const searching = searchJobId !== null && !isTerminal(searchStatus);
  const searchFailed =
    searchStatus === 'failed' || searchStatus === 'dead' || searchStatus === 'cancelled';
  const pickStatus = pickJob.data?.status;
  const picking = pickJobId !== null && !isTerminal(pickStatus);
  const pickFailed = pickStatus === 'failed' || pickStatus === 'dead' || pickStatus === 'cancelled';

  // Ref evita reexecutar o efeito (e reenviar "alterada") a cada render do pai.
  const onPickedRef = useRef(onPicked);
  useEffect(() => {
    onPickedRef.current = onPicked;
  });

  useEffect(() => {
    if (pickStatus === 'succeeded') {
      void queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) });
      onPickedRef.current?.();
    }
  }, [pickStatus, projectId, productionId, queryClient]);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const term = query.trim();
    if (term === '') return;
    setError(null);
    setSubmitted(term);
    setPickJobId(null);
    try {
      const accepted = await apiRequest<JobAccepted>(
        'POST',
        `/api/v1/projects/${projectId}/productions/${productionId}/scenes/${sceneId}/actions/search`,
        { body: { query: term } },
      );
      setSearchJobId(accepted.job_id);
    } catch {
      setError(t('scenes.picker.failed'));
    }
  }

  async function pick(externalId: string) {
    setError(null);
    try {
      const accepted = await apiRequest<JobAccepted>(
        'POST',
        `/api/v1/projects/${projectId}/productions/${productionId}/scenes/${sceneId}/actions/pick`,
        { body: { query: submitted, external_id: externalId } },
      );
      setPickJobId(accepted.job_id);
    } catch {
      setError(t('scenes.picker.failed'));
    }
  }

  return (
    <section aria-label={t('scenes.picker.title')} className="flex flex-col gap-3">
      <form onSubmit={(event) => void search(event)} className="flex gap-2">
        <label className="flex-1">
          <span className="sr-only">{t('scenes.term.label')}</span>
          <input
            type="text"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
            }}
            className="w-full rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <button type="submit" disabled={query.trim() === '' || searching}>
          {t('scenes.picker.search')}
        </button>
      </form>

      {searching ? <p role="status">{t('scenes.picker.searching')}</p> : null}
      {picking ? <p role="status">{t('scenes.picker.applying')}</p> : null}
      {searchFailed || pickFailed || error ? (
        <p role="alert" className="text-sm text-danger-fg">
          {error ?? t('scenes.picker.failed')}
        </p>
      ) : null}
      {searchStatus === 'succeeded' && candidates.length === 0 ? (
        <p>{t('scenes.picker.noResults')}</p>
      ) : null}
      {candidates.length > 0 ? (
        <ul className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {candidates.map((candidate) => (
            <CandidateCard
              key={candidate.external_id}
              candidate={candidate}
              disabled={picking}
              onUse={() => {
                void pick(candidate.external_id);
              }}
            />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
