// Painel "Pronto para publicar" (F1-T26b): agendar no YouTube ou exportar para publicação manual.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import {
  usePublishingStatus,
  useYoutubeDisconnect,
} from '@/features/publishing/useYoutubeConnection';
import { formatSlot } from '@/features/strategy/PostingTimesTab';
import { usePostingTimes } from '@/features/strategy/usePostingTimes';
import { t } from '@/lib/i18n';

import { zonedToUtc } from '@/lib/zoned';

const ACTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}';
const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';

interface FinalApprovalProps {
  projectId: string;
  productionId: string;
  timeZone: string;
  allowedActions: string[];
  blocking: boolean;
}

export function FinalApproval({
  projectId,
  productionId,
  timeZone,
  allowedActions,
  blocking,
}: FinalApprovalProps) {
  const path = { project_id: projectId, production_id: productionId };
  const queryClient = useQueryClient();
  const publishing = usePublishingStatus(projectId);
  const postingTimes = usePostingTimes(projectId);
  const act = api.useMutation('post', ACTION_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] }),
  });
  const disconnect = useYoutubeDisconnect();
  const [disconnecting, setDisconnecting] = useState(false);
  const [when, setWhen] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const canSchedule = allowedActions.includes('schedule');
  const canExport = allowedActions.includes('export');
  const scheduleReason = blocking
    ? t('studio.final.blocked')
    : !canSchedule
      ? t('studio.final.notAllowed')
      : when === ''
        ? t('studio.final.pickDate')
        : null;
  const exportReason = blocking
    ? t('studio.final.blocked')
    : !canExport
      ? t('studio.final.notAllowed')
      : null;
  const youtube = publishing.data?.youtube;
  const unaudited = youtube?.connected === true && !youtube.audit_approved;

  const schedule = () => {
    const at = zonedToUtc(when, timeZone).toISOString();
    act.mutate(
      {
        params: { path: { ...path, action: 'schedule' } },
        body: { scheduled_at: at },
      },
      {
        onSuccess: () => {
          setMessage(t('studio.final.scheduled'));
        },
      },
    );
  };

  return (
    <section
      aria-labelledby="final-title"
      className="flex max-w-2xl flex-col gap-4 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <h2 id="final-title" className="text-lg font-medium text-text">
        {t('studio.final.title')}
      </h2>

      {unaudited ? (
        <p role="note" className="rounded-md border border-warning p-2 text-sm text-warning-fg">
          {t('studio.final.unaudited')}
        </p>
      ) : null}

      <div className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t('studio.final.when')} ({timeZone})
          <input
            type="datetime-local"
            value={when}
            onChange={(event) => {
              setWhen(event.target.value);
            }}
            className="rounded-md border border-border bg-bg p-2 text-text"
          />
        </label>
        {postingTimes.data && postingTimes.data.suggestions.length > 0 ? (
          <div className="flex flex-col gap-1">
            <span className="text-sm text-muted">
              {t('studio.final.suggestions')} ·{' '}
              {postingTimes.data.source === 'own_data'
                ? t('strategy.posting.basedOn').replace(
                    '{count}',
                    String(postingTimes.data.sample_size),
                  )
                : t('strategy.posting.nicheDefault')}
            </span>
            <div className="flex flex-wrap gap-2">
              {postingTimes.data.suggestions.map((slot) => (
                <button
                  key={slot.starts_at}
                  type="button"
                  onClick={() => {
                    setWhen(slot.local_time);
                  }}
                  className="rounded-md border border-border px-2 py-1 text-sm text-text"
                >
                  {t('studio.final.useSlot').replace(
                    '{when}',
                    formatSlot(slot.starts_at, timeZone),
                  )}
                </button>
              ))}
            </div>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={scheduleReason !== null || act.isPending}
            aria-describedby={scheduleReason ? 'schedule-reason' : undefined}
            onClick={() => {
              setConfirming(true);
            }}
            className="rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
          >
            {t('studio.final.schedule')}
          </button>
          <button
            type="button"
            disabled={exportReason !== null || act.isPending}
            aria-describedby={exportReason ? 'export-reason' : undefined}
            onClick={() => {
              act.mutate(
                { params: { path: { ...path, action: 'export' } } },
                {
                  onSuccess: () => {
                    setMessage(t('studio.final.exported'));
                  },
                },
              );
            }}
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
          >
            {t('studio.final.export')}
          </button>
        </div>
        {scheduleReason ? (
          <p id="schedule-reason" className="text-sm text-muted">
            {scheduleReason}
          </p>
        ) : null}
        {exportReason ? (
          <p id="export-reason" className="text-sm text-muted">
            {exportReason}
          </p>
        ) : null}
      </div>

      {message ? (
        <p role="status" className="text-sm text-muted">
          {message}
        </p>
      ) : null}
      {act.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('studio.action.failed')}
        </p>
      ) : null}

      {youtube?.connected === true ? (
        <div className="flex flex-col gap-1 border-t border-border pt-3">
          <button
            type="button"
            disabled={disconnect.isPending}
            onClick={() => {
              setDisconnecting(true);
            }}
            className="self-start rounded-md border border-border px-3 py-1.5 text-sm text-danger-fg disabled:opacity-50"
          >
            {t('studio.final.disconnect')}
          </button>
          {disconnect.isError ? (
            <p role="alert" className="text-sm text-danger-fg">
              {t('studio.final.disconnectFailed')}
            </p>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={disconnecting}
        title={t('studio.final.disconnectTitle')}
        description={t('studio.final.disconnectDescription')}
        confirmLabel={t('studio.final.disconnectLabel')}
        danger
        onCancel={() => {
          setDisconnecting(false);
        }}
        onConfirm={() => {
          setDisconnecting(false);
          disconnect.mutate(
            { params: { path: { project_id: projectId } } },
            {
              onSuccess: () => {
                setMessage(t('studio.final.disconnected'));
              },
            },
          );
        }}
      />
      <ConfirmDialog
        open={confirming}
        title={t('studio.final.confirmTitle')}
        description={`${t('studio.final.confirmDescription')} ${when.replace('T', ' ')} (${timeZone}).`}
        confirmLabel={t('studio.final.confirmLabel')}
        onCancel={() => {
          setConfirming(false);
        }}
        onConfirm={() => {
          setConfirming(false);
          schedule();
        }}
      />
    </section>
  );
}
