import { useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { api, fetchClient } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';
import { throwIfProblem } from '@/lib/problem';

/**
 * Botão ⏻: encerrar sessão (login ligado) e sair do app com confirmação (F0-T26).
 * É um botão que revela uma lista (sem `role=menu`, que exigiria teclado de menu): Esc e o clique
 * fora fecham, e o foco volta ao botão.
 */
export function PowerMenu() {
  const navigate = useNavigate();
  const status = api.useQuery('get', '/api/v1/auth/status');
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [closed, setClosed] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const listId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onPointer = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onPointer);
    };
  }, [open]);

  async function logout() {
    setFailure(null);
    try {
      const { error } = await fetchClient.POST('/api/v1/auth/logout');
      throwIfProblem(error);
      setOpen(false);
      void navigate('/login');
    } catch {
      // Só sai da tela se o servidor confirmou: senão a sessão continua valendo e o usuário
      // acharia que encerrou.
      setFailure(t('power.failed'));
    }
  }

  async function shutdown() {
    setConfirming(false);
    setFailure(null);
    try {
      const { error } = await fetchClient.POST('/api/v1/system/shutdown');
      throwIfProblem(error);
      setClosed(true);
    } catch {
      setFailure(t('power.failed'));
      setOpen(true);
    }
  }

  if (closed) {
    return (
      <p role="status" className="p-4 text-sm">
        {t('power.closed')}
      </p>
    );
  }

  return (
    <div className="relative" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={t('power.button')}
        onClick={() => {
          setOpen((value) => !value);
        }}
        className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-text"
      >
        <span aria-hidden="true">⏻</span>
      </button>
      {open && (
        <div
          id={listId}
          className="absolute right-0 z-40 mt-1 w-56 space-y-1 rounded-[var(--radius-control)] border border-border bg-surface p-1 text-sm shadow"
        >
          {status.data?.login_enabled && (
            <button
              type="button"
              onClick={() => void logout()}
              className="w-full rounded px-2 py-1.5 text-left hover:bg-surface-2"
            >
              {t('power.logout')}
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              setConfirming(true);
            }}
            className="w-full rounded px-2 py-1.5 text-left text-danger-fg hover:bg-surface-2"
          >
            {t('power.quit')}
          </button>
          {failure && (
            <p role="alert" className="px-2 py-1 text-danger-fg">
              {failure}
            </p>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirming}
        title={t('power.quit')}
        description={t('power.quitHelp')}
        confirmLabel={t('power.quit')}
        danger
        onConfirm={() => void shutdown()}
        onCancel={() => {
          setConfirming(false);
        }}
      />
    </div>
  );
}
