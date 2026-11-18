import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import { fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { TOKEN_REQUIRED_EVENT } from '@/app/providers';

/** Só no `vite` (DEV): pede o token impresso no log do backend e cria o cookie de sessão. */
export function DevTokenGate() {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState('');
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!import.meta.env.DEV) return undefined;
    const show = () => {
      setOpen(true);
    };
    window.addEventListener(TOKEN_REQUIRED_EVENT, show);
    return () => {
      window.removeEventListener(TOKEN_REQUIRED_EVENT, show);
    };
  }, []);

  if (!import.meta.env.DEV || !open) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const { response } = await fetchClient.POST('/api/v1/session/bootstrap', { body: { token } });
    if (response.ok) {
      window.location.reload();
    } else {
      setError(true);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        void submit(event);
      }}
      role="dialog"
      aria-label={t('devToken.title')}
      className="fixed inset-x-4 bottom-4 z-50 rounded-[var(--radius-card)] border border-border bg-surface p-4 shadow-lg md:left-auto md:right-6 md:w-96"
    >
      <h2 className="font-semibold text-text">{t('devToken.title')}</h2>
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
  );
}
