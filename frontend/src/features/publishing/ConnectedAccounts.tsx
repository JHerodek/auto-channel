// Configurações do projeto › Contas conectadas: conectar e desconectar o YouTube (ADR-013).
// O OAuth acontece no navegador do sistema (nova aba); aqui só se consulta o estado até conectar.
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

import { NetworkConnectionCard } from './NetworkConnectionCard';
import { CONNECTABLE_PLATFORMS, usePlatformAccounts } from './useNetworkConnection';
import { usePublishingStatus, useYoutubeDisconnect } from './useYoutubeConnection';

const START_PATH = '/api/v1/projects/{project_id}/oauth/youtube/start';
const POLL_MS = 2000;
export const CONNECT_TIMEOUT_MS = 5 * 60_000;
const CREDENTIALS_PATH = '/settings/providers';

type Phase = 'idle' | 'connecting' | 'timeout';

/** Só o endereço de consentimento do Google (https) é aberto; qualquer outro é recusado. */
export function isGoogleAuthorizeUrl(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 'accounts.google.com';
  } catch {
    return false;
  }
}

function errorCode(error: unknown): string | null {
  const code = (error as { code?: unknown } | null)?.code;
  return typeof code === 'string' ? code : null;
}

export function ConnectedAccounts({ projectId }: { projectId: string }) {
  const [phase, setPhase] = useState<Phase>('idle');
  const [authorizeUrl, setAuthorizeUrl] = useState<string | null>(null);
  const [badUrl, setBadUrl] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  const status = usePublishingStatus(projectId, (data) =>
    phase === 'connecting' && data?.youtube.connected !== true ? POLL_MS : false,
  );
  const start = api.useMutation('post', START_PATH);
  const disconnect = useYoutubeDisconnect();
  const platforms = usePlatformAccounts(projectId);
  const youtube = status.data?.youtube;
  const connected = youtube?.connected === true;
  // Conectou durante a espera: o polling para e a tela mostra o aviso, sem setState em efeito.
  const waiting = phase === 'connecting' && !connected;
  const justConnected = phase === 'connecting' && connected;

  // Limite de tempo da espera.
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setTimeout(() => {
      setPhase('timeout');
    }, CONNECT_TIMEOUT_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [waiting]);

  const connect = () => {
    setNotice(null);
    setBadUrl(false);
    start.mutate(
      { params: { path: { project_id: projectId } } },
      {
        onSuccess: (data) => {
          const url = (data as { authorize_url?: unknown }).authorize_url;
          if (!isGoogleAuthorizeUrl(url)) {
            setBadUrl(true);
            return;
          }
          setAuthorizeUrl(url);
          setPhase('connecting');
          window.open(url, '_blank', 'noopener,noreferrer');
        },
      },
    );
  };

  const cancel = () => {
    setPhase('idle');
    setAuthorizeUrl(null);
  };

  const clientMissing = start.isError && errorCode(start.error) === 'oauth.client_not_configured';
  const stateText = connected
    ? t('accounts.youtube.connected')
    : waiting
      ? t('accounts.youtube.connecting')
      : t('accounts.youtube.disconnected');

  return (
    <section aria-labelledby="accounts-title" className="max-w-2xl space-y-4">
      <h1 id="accounts-title" className="text-lg font-semibold">
        {t('settings.project.accounts')}
      </h1>
      <article
        aria-labelledby="youtube-title"
        className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4"
      >
        <h2 id="youtube-title" className="text-base font-medium text-text">
          {t('accounts.youtube.title')}
        </h2>
        <p className="text-sm text-muted">{t('accounts.youtube.intro')}</p>

        <p className="text-sm text-text">
          <span className="text-muted">{t('accounts.youtube.statusLabel')}: </span>
          <span aria-live="polite" role="status" className="font-medium">
            {status.isPending ? t('app.loading') : stateText}
          </span>
        </p>
        {connected ? (
          <p className="text-sm text-muted">
            {youtube.audit_approved ? t('accounts.youtube.auditOk') : t('accounts.youtube.audit')}
          </p>
        ) : null}
        {(justConnected ? t('accounts.youtube.justConnected') : notice) ? (
          <p role="status" className="text-sm text-muted">
            {justConnected ? t('accounts.youtube.justConnected') : notice}
          </p>
        ) : null}
        {status.isError ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('accounts.youtube.loadError')}
          </p>
        ) : null}

        {waiting ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-muted">{t('accounts.youtube.waiting')}</p>
            <div className="flex flex-wrap items-center gap-3">
              {authorizeUrl ? (
                <a
                  href={authorizeUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-sm text-accent-fg underline"
                >
                  {t('accounts.youtube.reopen')}
                </a>
              ) : null}
              <button
                type="button"
                onClick={cancel}
                className="rounded-md border border-border px-3 py-1.5 text-sm text-text"
              >
                {t('accounts.youtube.cancel')}
              </button>
            </div>
          </div>
        ) : null}

        {phase === 'timeout' && !connected ? (
          <div className="flex flex-col gap-2">
            <p role="alert" className="text-sm text-danger-fg">
              {t('accounts.youtube.timeout')}
            </p>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                disabled={start.isPending}
                onClick={connect}
                className="rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
              >
                {t('accounts.youtube.retry')}
              </button>
              <button
                type="button"
                onClick={cancel}
                className="rounded-md border border-border px-3 py-1.5 text-sm text-text"
              >
                {t('accounts.youtube.cancel')}
              </button>
            </div>
          </div>
        ) : null}

        {clientMissing ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('accounts.youtube.clientMissing')}{' '}
            <Link to={CREDENTIALS_PATH} className="underline">
              {t('accounts.youtube.clientMissingLink')}
            </Link>
          </p>
        ) : start.isError ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('accounts.youtube.startFailed')}
          </p>
        ) : null}
        {badUrl ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('accounts.youtube.badUrl')}
          </p>
        ) : null}

        {!status.isPending && !connected && phase === 'idle' ? (
          <button
            type="button"
            disabled={start.isPending}
            onClick={connect}
            className="self-start rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
          >
            {start.isPending ? t('accounts.youtube.starting') : t('accounts.youtube.connect')}
          </button>
        ) : null}

        {connected ? (
          <div className="flex flex-col gap-1">
            <button
              type="button"
              disabled={disconnect.isPending}
              onClick={() => {
                setConfirming(true);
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
      </article>

      {platforms.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('accounts.network.loadError')}
        </p>
      ) : null}
      {CONNECTABLE_PLATFORMS.map((platform) => (
        <NetworkConnectionCard key={platform} projectId={projectId} platform={platform} />
      ))}

      <ConfirmDialog
        open={confirming}
        title={t('studio.final.disconnectTitle')}
        description={t('studio.final.disconnectDescription')}
        confirmLabel={t('studio.final.disconnectLabel')}
        danger
        onCancel={() => {
          setConfirming(false);
        }}
        onConfirm={() => {
          setConfirming(false);
          setPhase('idle');
          setAuthorizeUrl(null);
          disconnect.mutate(
            { params: { path: { project_id: projectId } } },
            {
              onSuccess: () => {
                setNotice(t('studio.final.disconnected'));
              },
            },
          );
        }}
      />
    </section>
  );
}
