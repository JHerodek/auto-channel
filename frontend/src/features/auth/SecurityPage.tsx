import { useState } from 'react';
import type { FormEvent, ReactNode } from 'react';

import { api, fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

const MIN_PASSWORD = 8;
const AUTO_LOCK_MIN = 5;
const AUTO_LOCK_MAX = 480;

type Note = { kind: 'ok' | 'error'; text: string } | null;

/** Erro de validação local: a mensagem já é para o usuário e aparece como está. */
class InputError extends Error {}

const INPUT = 'mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1';
const PRIMARY =
  'rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50';
const SECONDARY =
  'rounded-[var(--radius-control)] border border-border px-4 py-2 text-sm disabled:opacity-50';

/** Configurações › Segurança: login, senha, bloqueio por inatividade e código de recuperação. */
export default function SecurityPage() {
  const status = api.useQuery('get', '/api/v1/auth/status');
  const me = api.useQuery('get', '/api/v1/me');
  const [password, setPassword] = useState('');
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [lockMinutes, setLockMinutes] = useState<string | null>(null);
  const [code, setCode] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const enabled = status.data?.login_enabled ?? false;
  const lockValue = lockMinutes ?? String(me.data?.auto_lock_minutes ?? 30);

  /** Roda uma ação: mostra a causa se falhar (nunca fica em silêncio nem finge sucesso). */
  async function run(action: () => Promise<void>, success: string) {
    setBusy(true);
    setNote(null);
    try {
      await action();
      setNote({ kind: 'ok', text: success });
    } catch (failure) {
      const text =
        failure instanceof InputError
          ? failure.message
          : (problemMessage(failure) ?? t('security.failed'));
      setNote({ kind: 'error', text });
    } finally {
      setBusy(false);
    }
  }

  function requirePassword(value: string) {
    if (value.length < MIN_PASSWORD) throw new InputError(t('security.passwordTooShort'));
  }

  function showCode(recoveryCode: string) {
    setCode(recoveryCode);
    setConfirmed(false);
  }

  function onEnable(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      requirePassword(password);
      const { data, error } = await fetchClient.POST('/api/v1/auth/enable', {
        body: { password },
      });
      throwIfProblem(error);
      setPassword('');
      if (data) showCode(data.recovery_code);
      await status.refetch();
    }, t('security.enabled'));
  }

  function onChangePassword(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      requirePassword(next);
      const { error } = await fetchClient.POST('/api/v1/auth/change-password', {
        body: { old_password: current, new_password: next },
      });
      throwIfProblem(error);
      setCurrent('');
      setNext('');
    }, t('security.passwordChanged'));
  }

  function onRegenerate() {
    void run(async () => {
      const { data, error } = await fetchClient.POST('/api/v1/auth/recovery-code', {
        body: { password: current },
      });
      throwIfProblem(error);
      setCurrent('');
      if (data) showCode(data.recovery_code);
    }, t('security.codeRegenerated'));
  }

  function onDisable() {
    void run(async () => {
      const { error } = await fetchClient.POST('/api/v1/auth/disable', {
        body: { password: current },
      });
      throwIfProblem(error);
      setCurrent('');
      await status.refetch();
    }, t('security.disabled'));
  }

  function onSaveAutoLock(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const minutes = Number(lockValue);
      if (!Number.isInteger(minutes) || minutes < AUTO_LOCK_MIN || minutes > AUTO_LOCK_MAX) {
        throw new InputError(t('security.autoLockInvalid'));
      }
      const { error } = await fetchClient.PATCH('/api/v1/me', {
        body: { auto_lock_minutes: minutes },
      });
      throwIfProblem(error);
      await me.refetch();
      setLockMinutes(null);
    }, t('settings.saved'));
  }

  return (
    <section className="max-w-xl space-y-8">
      <h1 className="text-lg font-semibold">{t('security.title')}</h1>
      <p
        role={note?.kind === 'error' ? 'alert' : 'status'}
        aria-live="polite"
        className={`min-h-5 text-sm ${note?.kind === 'error' ? 'text-danger-fg' : 'text-muted'}`}
      >
        {note?.text}
      </p>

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
              onChange={(event) => {
                setConfirmed(event.target.checked);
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
            className={SECONDARY}
          >
            {t('security.codeClose')}
          </button>
        </div>
      )}

      {!enabled && (
        <form onSubmit={onEnable} className="space-y-3">
          <Field label={t('security.newPassword')}>
            <input
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
              }}
              className={INPUT}
            />
          </Field>
          <p className="text-xs text-muted">{t('security.passwordHint')}</p>
          <button type="submit" disabled={busy} className={PRIMARY}>
            {t('security.enable')}
          </button>
        </form>
      )}

      {enabled && (
        <>
          <form onSubmit={onChangePassword} className="space-y-3">
            <h3 className="font-medium">{t('security.changeTitle')}</h3>
            <Field label={t('security.currentPassword')}>
              <input
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={(event) => {
                  setCurrent(event.target.value);
                }}
                className={INPUT}
              />
            </Field>
            <Field label={t('security.newPasswordLabel')}>
              <input
                type="password"
                autoComplete="new-password"
                value={next}
                onChange={(event) => {
                  setNext(event.target.value);
                }}
                className={INPUT}
              />
            </Field>
            <button type="submit" disabled={busy} className={SECONDARY}>
              {t('security.change')}
            </button>
          </form>
          <div className="space-y-3">
            <h3 className="font-medium">{t('security.sensitiveTitle')}</h3>
            <p className="text-xs text-muted">{t('security.sensitiveHelp')}</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy} onClick={onRegenerate} className={SECONDARY}>
                {t('security.regenerate')}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={onDisable}
                className="rounded-[var(--radius-control)] border border-danger px-4 py-2 text-sm text-danger-fg disabled:opacity-50"
              >
                {t('security.disable')}
              </button>
            </div>
          </div>
        </>
      )}

      {/* noValidate: a validação de 5 a 480 é nossa, com mensagem em português na tela. */}
      <form onSubmit={onSaveAutoLock} noValidate className="space-y-3">
        <Field label={t('security.autoLock')}>
          <input
            type="number"
            min={AUTO_LOCK_MIN}
            max={AUTO_LOCK_MAX}
            value={lockValue}
            onChange={(event) => {
              setLockMinutes(event.target.value);
            }}
            className={`${INPUT} w-32`}
          />
        </Field>
        <button type="submit" disabled={busy} className={SECONDARY}>
          {t('security.saveAutoLock')}
        </button>
      </form>
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span>{label}</span>
      {children}
    </label>
  );
}
