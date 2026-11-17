import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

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
    if (wait > 0 || busy) return;
    setBusy(true);
    setError(null);
    try {
      const { error: problem, response } = await fetchClient.POST('/api/v1/auth/login', {
        body: { password },
      });
      if (!problem) {
        setPassword('');
        void navigate('/', { replace: true });
        return;
      }
      if (response.status === 429) {
        setPassword('');
        setWait(Number(response.headers.get('Retry-After') ?? '5'));
        setError(t('login.locked'));
      } else if (response.status === 401) {
        setPassword('');
        setError(t('login.invalid'));
      } else {
        // 5xx ou outro erro: não é "senha incorreta", e a senha digitada é mantida.
        setError(problemMessage(problem) ?? t('login.error'));
      }
    } catch {
      // Sem resposta (rede caiu, backend parado): a senha digitada é mantida para tentar de novo.
      setError(t('login.network'));
    } finally {
      setBusy(false);
    }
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
        <p role="alert" className="min-h-5 text-sm text-danger-fg">
          {error}
          {wait > 0 ? ` ${t('login.retryIn')} ${String(wait)} ${t('login.seconds')}` : ''}
        </p>
        <button
          type="submit"
          disabled={busy || wait > 0}
          className="w-full rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('login.submit')}
        </button>
      </form>
    </main>
  );
}
