import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { api, fetchClient } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

/** Menu ⏻: encerrar sessão (login ligado) e sair do app com confirmação (F0-T26). */
export function PowerMenu() {
  const navigate = useNavigate();
  const status = api.useQuery('get', '/api/v1/auth/status');
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [closed, setClosed] = useState(false);

  async function logout() {
    await fetchClient.POST('/api/v1/auth/logout');
    setOpen(false);
    void navigate('/login');
  }

  async function shutdown() {
    setConfirming(false);
    await fetchClient.POST('/api/v1/system/shutdown');
    setClosed(true);
  }

  if (closed) {
    return (
      <p role="status" className="p-4 text-sm">
        {t('power.closed')}
      </p>
    );
  }

  return (
    <div className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('topbar.logout')}
        onClick={() => {
          setOpen((value) => !value);
        }}
        className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-text"
      >
        ⏻
      </button>
      {open && (
        <ul
          role="menu"
          className="absolute right-0 z-40 mt-1 w-56 rounded-[var(--radius-control)] border border-border bg-surface p-1 text-sm shadow"
        >
          {status.data?.login_enabled && (
            <li role="none">
              <button
                role="menuitem"
                type="button"
                onClick={() => void logout()}
                className="w-full rounded px-2 py-1.5 text-left hover:bg-surface-2"
              >
                {t('power.logout')}
              </button>
            </li>
          )}
          <li role="none">
            <button
              role="menuitem"
              type="button"
              onClick={() => {
                setOpen(false);
                setConfirming(true);
              }}
              className="w-full rounded px-2 py-1.5 text-left text-danger hover:bg-surface-2"
            >
              {t('power.quit')}
            </button>
          </li>
        </ul>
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
