import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';

/** Tela `/login` (login ligado). Em 429 mostra a contagem regressiva do Retry-After. */
export default function LoginPage() {
  const navigate = useNavigate();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [wait, setWait] = useState(0);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const timer = window.setTimeout(() => {
      setWait((seconds) => seconds - 1);
    }, 1000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [wait]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (wait > 0) return;
    setBusy(true);
    setError(null);
    const { error: problem, response } = await fetchClient.POST('/api/v1/auth/login', {
      body: { password },
    });
    setBusy(false);
    setPassword('');
    if (!problem) {
      void navigate('/', { replace: true });
      return;
    }
    if (response.status === 429) {
      setWait(Number(response.headers.get('Retry-After') ?? '5'));
      setError(t('login.locked'));
      return;
    }
    setError(t('login.invalid'));
  }

  return (
    <main className="mx-auto mt-16 max-w-sm space-y-4 p-4">
      <h1 className="text-xl font-semibold">{t('login.title')}</h1>
      <form onSubmit={(event) => void handleSubmit(event)} className="space-y-3">
        <label className="block text-sm">
          <span>{t('login.password')}</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
          />
        </label>
        <p role="alert" className="min-h-5 text-sm text-danger">
          {error}
          {wait > 0 ? ` ${t('login.retryIn')} ${String(wait)} s.` : ''}
        </p>
        <button
          type="submit"
          disabled={busy || wait > 0}
          className="w-full rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          {t('login.submit')}
        </button>
      </form>
    </main>
  );
}
