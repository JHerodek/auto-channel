import { useState } from 'react';
import type { FormEvent } from 'react';

import { api, fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';

/** Configurações › Segurança: login, senha, bloqueio por inatividade e código de recuperação. */
export default function SecurityPage() {
  const status = api.useQuery('get', '/api/v1/auth/status');
  const me = api.useQuery('get', '/api/v1/me');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function enable(event: FormEvent) {
    event.preventDefault();
    const { data, error } = await fetchClient.POST('/api/v1/auth/enable', { body: { password } });
    setPassword('');
    if (error) {
      setMessage(t('security.failed'));
      return;
    }
    setCode(data.recovery_code);
    setConfirmed(false);
    void status.refetch();
  }

  async function disable(event: FormEvent) {
    event.preventDefault();
    const { error } = await fetchClient.POST('/api/v1/auth/disable', { body: { password } });
    setPassword('');
    setMessage(error ? t('security.failed') : t('security.disabled'));
    void status.refetch();
  }

  async function setAutoLock(minutes: number) {
    await fetchClient.PATCH('/api/v1/me', { body: { auto_lock_minutes: minutes } });
    setMessage(t('settings.saved'));
    void me.refetch();
  }

  const enabled = status.data?.login_enabled ?? false;

  return (
    <section className="max-w-xl space-y-6">
      <h2 className="text-lg font-semibold">{t('security.title')}</h2>
      <p aria-live="polite" className="text-sm text-muted">
        {message}
      </p>

      {!enabled && (
        <form onSubmit={(event) => void enable(event)} className="space-y-3">
          <label className="block text-sm">
            <span>{t('security.newPassword')}</span>
            <input
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
              className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            />
          </label>
          <button
            type="submit"
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-white"
          >
            {t('security.enable')}
          </button>
        </form>
      )}

      {code && (
        <div
          role="region"
          aria-label={t('security.codeTitle')}
          className="space-y-3 rounded-[var(--radius-card)] border border-border p-4"
        >
          <p className="text-sm">{t('security.codeHelp')}</p>
          <p className="font-mono text-lg">{code}</p>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => {
                setConfirmed(e.target.checked);
              }}
            />
            {t('security.codeSaved')}
          </label>
          <button
            type="button"
            disabled={!confirmed}
            onClick={() => {
              setCode(null);
            }}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm disabled:opacity-50"
          >
            {t('security.codeClose')}
          </button>
        </div>
      )}

      {enabled && (
        <form onSubmit={(event) => void disable(event)} className="space-y-3">
          <label className="block text-sm">
            <span>{t('security.currentPassword')}</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
              className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            />
          </label>
          <button
            type="submit"
            className="rounded-[var(--radius-control)] border border-danger px-4 py-2 text-sm text-danger"
          >
            {t('security.disable')}
          </button>
        </form>
      )}

      <label className="block text-sm">
        <span>{t('security.autoLock')}</span>
        <input
          type="number"
          min={5}
          max={480}
          defaultValue={me.data?.auto_lock_minutes ?? 30}
          onBlur={(event) => {
            void setAutoLock(Number(event.target.value));
          }}
          className="mt-1 w-32 rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
        />
      </label>
    </section>
  );
}
