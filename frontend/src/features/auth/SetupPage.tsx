import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';

import { fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

/** Senha mínima do painel online (perfil hybrid, F6-T05): a mesma regra do backend. */
export const SETUP_MIN_PASSWORD = 12;

/**
 * Primeiro acesso ao painel online (`/setup`, F6-T05). Só existe no perfil hybrid: sem senha
 * definida, o backend não serve nada além disto. O código de recuperação aparece uma única vez e
 * só sai da tela depois da confirmação, como na tela de Segurança (F0-T26).
 */
export default function SetupPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [setupToken, setSetupToken] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (password.length < SETUP_MIN_PASSWORD) {
      setError(t('setup.passwordTooShort'));
      return;
    }
    if (password !== confirmation) {
      setError(t('setup.mismatch'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const {
        data,
        error: problem,
        response,
      } = await fetchClient.POST('/api/v1/auth/setup', {
        body: { setup_token: setupToken, password },
      });
      if (data) {
        setSetupToken('');
        setPassword('');
        setConfirmation('');
        setRecoveryCode(data.recovery_code);
        return;
      }
      if (response.status === 409) {
        // Já configurado (outro navegador ou outra sessão): o caminho é entrar.
        void navigate('/login', { replace: true });
        return;
      }
      if (response.status === 401) {
        setError(t('setup.invalidToken'));
      } else {
        setError(problemMessage(problem) ?? t('setup.error'));
      }
    } catch {
      setError(t('login.network'));
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    // O cookie de sessão já foi criado: o status precisa ser relido antes de entrar no app.
    await queryClient.invalidateQueries();
    void navigate('/', { replace: true });
  }

  if (recoveryCode) {
    return (
      <main className="mx-auto mt-16 max-w-sm space-y-4 p-4">
        <h1 className="text-xl font-semibold">{t('setup.doneTitle')}</h1>
        <div
          role="region"
          aria-label={t('security.codeTitle')}
          className="space-y-3 rounded-[var(--radius-card)] border border-border p-4"
        >
          <p className="text-sm">{t('security.codeHelp')}</p>
          <p className="font-mono text-lg" data-testid="recovery-code">
            {recoveryCode}
          </p>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={saved}
              onChange={(event) => {
                setSaved(event.target.checked);
              }}
            />
            {t('security.codeSaved')}
          </label>
          <button
            type="button"
            disabled={!saved}
            onClick={() => void finish()}
            className="w-full rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
          >
            {t('setup.continue')}
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto mt-16 max-w-sm space-y-4 p-4">
      <h1 className="text-xl font-semibold">{t('setup.title')}</h1>
      <p className="text-sm text-muted">{t('setup.help')}</p>
      <form onSubmit={(event) => void handleSubmit(event)} className="space-y-3">
        <label className="block text-sm">
          <span>{t('setup.token')}</span>
          <input
            type="password"
            autoComplete="off"
            value={setupToken}
            onChange={(event) => {
              setSetupToken(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <label className="block text-sm">
          <span>{t('setup.password')}</span>
          <input
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <label className="block text-sm">
          <span>{t('setup.passwordConfirm')}</span>
          <input
            type="password"
            autoComplete="new-password"
            value={confirmation}
            onChange={(event) => {
              setConfirmation(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <p role="alert" className="min-h-5 text-sm text-danger-fg">
          {error}
        </p>
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('setup.submit')}
        </button>
      </form>
    </main>
  );
}
