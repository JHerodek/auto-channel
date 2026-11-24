import { useState } from 'react';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

const DIFF_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scripts/diff';

interface ScriptCompareProps {
  projectId: string;
  productionId: string;
  /** Números das versões do roteiro longo, em ordem crescente. */
  versions: number[];
}

/** Comparação de duas versões do roteiro: cena a cena, com diff de palavras (F3-T04, passo 4). */
export function ScriptCompare({ projectId, productionId, versions }: ScriptCompareProps) {
  const latest = versions[versions.length - 1];
  const previous = versions[versions.length - 2];
  const [from, setFrom] = useState<number | undefined>(previous);
  const [to, setTo] = useState<number | undefined>(latest);

  const enabled = from !== undefined && to !== undefined && from !== to;
  const diff = api.useQuery(
    'get',
    DIFF_PATH,
    {
      params: {
        path: { project_id: projectId, production_id: productionId },
        query: { from: from ?? 1, to: to ?? 1 },
      },
    },
    { enabled },
  );

  if (versions.length < 2) {
    return <p className="text-sm text-muted">{t('history.compare.needTwo')}</p>;
  }

  return (
    <section aria-labelledby="compare-title" className="flex flex-col gap-3">
      <h3 id="compare-title" className="font-semibold">
        {t('history.compare.title')}
      </h3>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          {t('history.compare.from')}
          <select
            value={from ?? ''}
            onChange={(event) => {
              setFrom(Number(event.target.value));
            }}
            className="rounded-md border border-border bg-surface px-2 py-1 text-text"
          >
            {versions.map((v) => (
              <option key={v} value={v}>
                {`v${String(v)}`}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2">
          {t('history.compare.to')}
          <select
            value={to ?? ''}
            onChange={(event) => {
              setTo(Number(event.target.value));
            }}
            className="rounded-md border border-border bg-surface px-2 py-1 text-text"
          >
            {versions.map((v) => (
              <option key={v} value={v}>
                {`v${String(v)}`}
              </option>
            ))}
          </select>
        </label>
      </div>

      {!enabled ? <p className="text-sm text-muted">{t('history.compare.pickDifferent')}</p> : null}
      {enabled && diff.isError ? (
        <QueryError message={t('history.compare.failed')} onRetry={() => void diff.refetch()} />
      ) : null}
      {enabled && diff.data === undefined && !diff.isError ? (
        <p className="text-sm text-muted">{t('history.compare.loading')}</p>
      ) : null}
      {enabled && diff.data !== undefined ? (
        <ol className="flex flex-col gap-2">
          {diff.data.map((scene, index) => (
            <li
              key={`${String(scene.before_position)}-${String(scene.after_position)}-${String(index)}`}
              className="flex flex-col gap-1 rounded-md border border-border bg-surface p-3"
            >
              <span className="text-xs font-medium text-muted">
                {t(`history.compare.status.${scene.status}`)}
                {scene.after_position !== null
                  ? ` · ${t('history.compare.scene')} ${String(scene.after_position + 1)}`
                  : ` · ${t('history.compare.scene')} ${String((scene.before_position ?? 0) + 1)}`}
              </span>
              {scene.words.length > 0 ? (
                <p className="leading-relaxed">
                  {scene.words.map((word, wordIndex) => {
                    const key = `${String(wordIndex)}-${word.op}`;
                    if (word.op === 'insert') {
                      return (
                        <ins key={key} className="font-medium text-success-fg underline">
                          {word.text}{' '}
                        </ins>
                      );
                    }
                    if (word.op === 'delete') {
                      return (
                        <del key={key} className="text-danger-fg line-through">
                          {word.text}{' '}
                        </del>
                      );
                    }
                    return <span key={key}>{word.text} </span>;
                  })}
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
