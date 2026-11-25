// Cartão de uma rede em Contas conectadas (TikTok, Instagram, Facebook): estado da conta com texto
// e ícone, Conectar (abre o consentimento da rede em nova aba) e Desconectar com confirmação.
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { ConfirmDialog } from '@/components/ConfirmDialog';
import { FOCUS_RING } from '@/features/distribution/shared';
import { t } from '@/lib/i18n';

import {
  INSTAGRAM_LOGIN_TYPES,
  useNetworkConnection,
  type AccountState,
  type ConnectablePlatform,
} from './useNetworkConnection';

const CREDENTIALS_PATH = '/settings/providers';

/** Ícone decorativo + cor por token; o estado sempre aparece também por extenso. */
const STATE_VISUAL = {
  connected: { icon: '✓', tone: 'text-success-fg' },
  expiring: { icon: '!', tone: 'text-warning-fg' },
  error: { icon: '✕', tone: 'text-danger-fg' },
  revoked: { icon: '⊘', tone: 'text-danger-fg' },
  disconnected: { icon: '○', tone: 'text-muted' },
} as const satisfies Record<AccountState, { icon: string; tone: string }>;

const BUTTON = `rounded-md px-3 py-1.5 text-sm disabled:opacity-50 ${FOCUS_RING}`;
const PRIMARY = `${BUTTON} bg-accent text-on-accent`;
const SECONDARY = `${BUTTON} border border-border text-text`;

function withName(text: string, name: string): string {
  return text.replace('{platform}', name);
}

export function NetworkConnectionCard({
  projectId,
  platform,
}: {
  projectId: string;
  platform: ConnectablePlatform;
}) {
  const [confirming, setConfirming] = useState(false);
  const conn = useNetworkConnection(projectId, platform);
  const name = t(`accounts.${platform}.title`);
  const { state } = conn;
  const visual = STATE_VISUAL[state];
  const ready = !conn.accounts.isPending && !conn.accounts.isError;
  const idle = conn.phase === 'idle';
  const needsConnect = state !== 'connected';
  const reconnect = state === 'expiring' || state === 'revoked' || state === 'error';
  const titleId = `network-${platform}-title`;

  return (
    <article
      aria-labelledby={titleId}
      className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <h2 id={titleId} className="text-base font-medium text-text">
        {name}
      </h2>
      <p className="text-sm text-muted">{t(`accounts.${platform}.intro`)}</p>

      <p className="text-sm text-text">
        <span className="text-muted">{t('accounts.network.statusLabel')}: </span>
        <span aria-live="polite" role="status" className="font-medium">
          {conn.accounts.isPending ? (
            t('app.loading')
          ) : conn.waiting ? (
            <>
              <span aria-hidden="true">… </span>
              {t('accounts.network.state.connecting')}
            </>
          ) : (
            <span className={visual.tone}>
              <span aria-hidden="true">{visual.icon} </span>
              {t(`accounts.network.state.${state}`)}
            </span>
          )}
        </span>
      </p>
      {state === 'expiring' || state === 'revoked' || state === 'error' ? (
        <p className="text-sm text-muted">{t(`accounts.network.hint.${state}`)}</p>
      ) : null}
      {conn.justConnected ? (
        <p role="status" className="text-sm text-muted">
          {withName(t('accounts.network.justConnected'), name)}
        </p>
      ) : null}
      {conn.justDisconnected ? (
        <p role="status" className="text-sm text-muted">
          {withName(t('accounts.network.disconnected'), name)}
        </p>
      ) : null}

      {platform === 'instagram' && ready && needsConnect && idle ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-text">
            {t('accounts.instagram.loginType')}
          </legend>
          {INSTAGRAM_LOGIN_TYPES.map((value) => (
            <label key={value} className="flex items-start gap-2 text-sm text-text">
              <input
                type="radio"
                name="instagram-login-type"
                value={value}
                checked={conn.loginType === value}
                onChange={() => {
                  conn.setLoginType(value);
                }}
                className={`mt-1 ${FOCUS_RING}`}
              />
              <span>
                <span className="font-medium">{t(`accounts.instagram.loginType.${value}`)}</span>
                <span className="block text-muted">
                  {t(`accounts.instagram.loginType.${value}.hint`)}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      ) : null}

      {conn.choice.active ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-text">{t('accounts.facebook.choose')}</legend>
          <p className="text-sm text-muted">{t('accounts.facebook.chooseHint')}</p>
          {conn.choice.pages.map((page) => (
            <label key={page.page_id} className="flex items-center gap-2 text-sm text-text">
              <input
                type="radio"
                name="facebook-page"
                value={page.page_id}
                checked={conn.choice.pageId === page.page_id}
                onChange={() => {
                  conn.choice.setPageId(page.page_id);
                }}
                className={FOCUS_RING}
              />
              <span className="font-medium">{page.name || page.page_id}</span>
            </label>
          ))}
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={conn.choice.pageId === '' || conn.choice.choosing}
              onClick={conn.choice.choose}
              className={PRIMARY}
            >
              {conn.choice.choosing
                ? t('accounts.facebook.choosing')
                : t('accounts.facebook.connectPage')}
            </button>
            <button
              type="button"
              disabled={conn.choice.cancelling || conn.choice.choosing}
              onClick={conn.choice.cancel}
              className={SECONDARY}
            >
              {t('accounts.network.cancel')}
            </button>
          </div>
        </fieldset>
      ) : null}
      {conn.choice.error ? (
        <p role="alert" className="text-sm text-danger-fg">
          <span aria-hidden="true">✕ </span>
          {t(`accounts.facebook.choose.${conn.choice.error}`)}
        </p>
      ) : null}
      {conn.choice.cancelFailed ? (
        <p role="alert" className="text-sm text-danger-fg">
          <span aria-hidden="true">✕ </span>
          {t('accounts.facebook.choose.cancelFailed')}
        </p>
      ) : null}

      {conn.waiting ? (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-muted">{withName(t('accounts.network.waiting'), name)}</p>
          <div className="flex flex-wrap items-center gap-3">
            {conn.authorizeUrl ? (
              <a
                href={conn.authorizeUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={`text-sm text-accent-fg underline ${FOCUS_RING}`}
              >
                {withName(t('accounts.network.reopen'), name)}
              </a>
            ) : null}
            <button type="button" onClick={conn.cancel} className={SECONDARY}>
              {t('accounts.network.cancel')}
            </button>
          </div>
        </div>
      ) : null}

      {conn.phase === 'timeout' && state !== 'connected' ? (
        <div className="flex flex-col gap-2">
          <p role="alert" className="text-sm text-danger-fg">
            {t('accounts.network.timeout')}
          </p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={conn.starting}
              onClick={conn.connect}
              className={PRIMARY}
            >
              {t('accounts.network.retry')}
            </button>
            <button type="button" onClick={conn.cancel} className={SECONDARY}>
              {t('accounts.network.cancel')}
            </button>
          </div>
        </div>
      ) : null}

      {conn.loginTypeMissing || conn.startError === 'loginType' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('accounts.instagram.loginTypeRequired')}
        </p>
      ) : null}
      {conn.startError === 'relay' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('accounts.network.relayMissing')}
        </p>
      ) : null}
      {conn.startError === 'appMissing' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {withName(t(`accounts.${platform}.appMissing`), name)}{' '}
          <Link to={CREDENTIALS_PATH} className="underline">
            {t('accounts.network.appMissingLink')}
          </Link>
        </p>
      ) : null}
      {conn.startError === 'generic' ? (
        <p role="alert" className="text-sm text-danger-fg">
          {withName(t('accounts.network.startFailed'), name)}
        </p>
      ) : null}
      {conn.badUrl ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('accounts.network.badUrl')}
        </p>
      ) : null}

      {ready && needsConnect && idle && !conn.choice.active ? (
        <button
          type="button"
          disabled={conn.starting}
          onClick={conn.connect}
          className={`self-start ${PRIMARY}`}
        >
          {conn.starting
            ? t('accounts.network.starting')
            : withName(
                t(reconnect ? 'accounts.network.reconnect' : 'accounts.network.connect'),
                name,
              )}
        </button>
      ) : null}

      {ready && state !== 'disconnected' ? (
        <button
          type="button"
          disabled={conn.disconnecting}
          onClick={() => {
            setConfirming(true);
          }}
          className={`self-start ${SECONDARY} text-danger-fg`}
        >
          {withName(t('accounts.network.disconnect'), name)}
        </button>
      ) : null}
      {conn.disconnectError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {conn.disconnectError === 'notConnected'
            ? withName(t('accounts.network.notConnected'), name)
            : withName(t('accounts.network.disconnectFailed'), name)}
        </p>
      ) : null}

      <ConfirmDialog
        open={confirming}
        title={withName(t('accounts.network.disconnectTitle'), name)}
        description={withName(t('accounts.network.disconnectDescription'), name)}
        confirmLabel={t('accounts.network.disconnectConfirm')}
        danger
        onCancel={() => {
          setConfirming(false);
        }}
        onConfirm={() => {
          setConfirming(false);
          conn.confirmDisconnect();
        }}
      />
    </article>
  );
}
