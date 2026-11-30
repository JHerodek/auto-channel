import { useState } from 'react';
import type { FormEvent } from 'react';

import { fetchClient } from '@/api/client';
import { clearTokenRequired, useTokenRequired } from '@/app/tokenRequired';
import { t } from '@/lib/i18n';

/** Só no `vite` (DEV): avisa que a API pediu o token e leva à página que o recebe. */
export function DevTokenNotice() {
  const required = useTokenRequired();
  const [dismissed, setDismissed] = useState(false);

  if (!import.meta.env.DEV || !required || dismissed) return null;
  if (window.location.pathname === '/dev-token') return null;

  return (
    <div
      role="dialog"
      aria-labelledby="dev-token-notice-title"
      className="fixed inset-x-4 bottom-4 z-50 rounded-[var(--radius-card)] border border-border bg-surface p-4 shadow-lg md:left-auto md:right-6 md:w-96"
    >
      <h2 id="dev-token-notice-title" className="font-semibold text-text">
        {t('devToken.notice.title')}
      </h2>
      <p className="mt-1 text-sm text-muted">{t('devToken.notice.body')}</p>
      <div className="mt-3 flex gap-2">
        <a
          href="/dev-token"
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-on-accent focus-visible:outline focus-visible:outline-2"
        >
          {t('devToken.notice.action')}
        </a>
        <button
          type="button"
          onClick={() => {
            setDismissed(true);
          }}
          className="rounded-[var(--radius-control)] border border-border px-4 py-2 text-text focus-visible:outline focus-visible:outline-2"
        >
          {t('devToken.notice.close')}
        </button>
      </div>
    </div>
  );
}

/** Página `/dev-token` (só dev): cola o token impresso no log do backend e cria o cookie de sessão. */
export function DevTokenPage() {
  const [token, setToken] = useState('');
  const [error, setError] = useState(false);

  if (!import.meta.env.DEV) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const { response } = await fetchClient.POST('/api/v1/session/bootstrap', { body: { token } });
    if (response.ok) {
      clearTokenRequired();
      window.location.assign('/');
    } else {
      setError(true);
    }
  }

  return (
    <main className="mx-auto mt-16 max-w-md p-6">
      <form
        onSubmit={(event) => {
          void submit(event);
        }}
        aria-labelledby="dev-token-page-title"
        className="rounded-[var(--radius-card)] border border-border bg-surface p-4"
      >
        <h1 id="dev-token-page-title" className="font-semibold text-text">
          {t('devToken.title')}
        </h1>
        <p className="text-sm text-muted">{t('devToken.hint')}</p>
        <label className="mt-2 block text-sm text-text">
          <span className="sr-only">{t('devToken.title')}</span>
          <input
            type="password"
            value={token}
            onChange={(event) => {
              setToken(event.target.value);
            }}
            className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 text-text"
            autoComplete="off"
          />
        </label>
        {error ? (
          <p role="alert" className="mt-2 text-sm text-danger-fg">
            {t('devToken.error')}
          </p>
        ) : null}
        <button
          type="submit"
          className="mt-3 rounded-[var(--radius-control)] bg-accent px-4 py-2 text-on-accent focus-visible:outline focus-visible:outline-2"
        >
          {t('devToken.submit')}
        </button>
      </form>
    </main>
  );
}
