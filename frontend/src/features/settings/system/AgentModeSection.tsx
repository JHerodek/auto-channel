import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import { t } from '@/lib/i18n';

/** Espelho do contrato de `desktop/src/shared/ipc.ts` (o frontend não importa o desktop). */
export type AgentStatus = {
  enabled: boolean;
  url: string;
  state: 'stopped' | 'running' | 'failed';
  detail: string;
  hasSecrets: boolean;
};
export type AgentConfigureInput = {
  enabled: boolean;
  url: string;
  token?: string;
  signingKey?: string;
};
type AgentBridge = {
  agentStatus?: () => Promise<AgentStatus>;
  agentConfigure?: (input: AgentConfigureInput) => Promise<AgentStatus>;
};

const POLL_MS = 5000;

function agentBridge(): AgentBridge | undefined {
  return (window as unknown as { autochannel?: AgentBridge }).autochannel;
}

/**
 * Modo agente (F6-T05): o PC do usuário renderiza segmentos para o painel online. Só aparece no
 * app desktop. Token e chave são enviados uma vez, guardados cifrados pelo sistema e apagados
 * desta tela assim que são gravados.
 */
export function AgentModeSection() {
  const bridge = agentBridge();
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [signingKey, setSigningKey] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const read = agentBridge()?.agentStatus;
    if (!read) return undefined;
    let active = true;
    const load = () => {
      read().then(
        (next) => {
          if (!active) return;
          setStatus(next);
          setEnabled(next.enabled);
          setUrl((current) => (current === '' ? next.url : current));
        },
        () => {
          if (active) setError(t('system.agent.error'));
        },
      );
    };
    load();
    const timer = window.setInterval(load, POLL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  if (!bridge?.agentStatus || !bridge.agentConfigure) return null;
  const configure = bridge.agentConfigure;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const next = await configure({
        enabled,
        url: url.trim(),
        ...(token.trim() ? { token: token.trim() } : {}),
        ...(signingKey.trim() ? { signingKey: signingKey.trim() } : {}),
      });
      // Os segredos saem da tela assim que o processo principal os aceita.
      setToken('');
      setSigningKey('');
      setStatus(next);
      setEnabled(next.enabled);
      setSaved(true);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t('system.agent.error'));
    } finally {
      setBusy(false);
    }
  }

  const stateLabel =
    status?.state === 'running'
      ? t('system.agent.running')
      : status?.state === 'failed'
        ? t('system.agent.failed')
        : t('system.agent.stopped');

  return (
    <section aria-labelledby="agent-mode-title" className="space-y-4">
      <h2 id="agent-mode-title" className="text-base font-semibold">
        {t('system.agent.title')}
      </h2>
      <p className="text-sm text-muted">{t('system.agent.help')}</p>
      <p role="status" className="text-sm">
        {stateLabel}
        {status?.detail ? ` · ${status.detail}` : ''}
      </p>
      <form onSubmit={(event) => void handleSubmit(event)} className="space-y-3">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => {
              setEnabled(event.target.checked);
            }}
          />
          {t('system.agent.enabled')}
        </label>
        <label className="block text-sm">
          <span>{t('system.agent.url')}</span>
          <input
            type="url"
            value={url}
            placeholder="https://painel.exemplo.com"
            onChange={(event) => {
              setUrl(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <label className="block text-sm">
          <span>{t('system.agent.token')}</span>
          <input
            type="password"
            autoComplete="off"
            value={token}
            placeholder={status?.hasSecrets ? t('system.agent.keep') : ''}
            onChange={(event) => {
              setToken(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <label className="block text-sm">
          <span>{t('system.agent.signingKey')}</span>
          <input
            type="password"
            autoComplete="off"
            value={signingKey}
            placeholder={status?.hasSecrets ? t('system.agent.keep') : ''}
            onChange={(event) => {
              setSigningKey(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <p className="text-xs text-muted">
          {status?.hasSecrets ? t('system.agent.stored') : t('system.agent.notStored')}
        </p>
        <p role="alert" className="min-h-5 text-sm text-danger-fg">
          {error}
        </p>
        {saved && (
          <p role="status" className="text-sm">
            {t('system.agent.saved')}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('system.agent.save')}
        </button>
      </form>
    </section>
  );
}
