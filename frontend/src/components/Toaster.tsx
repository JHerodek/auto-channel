// Avisos curtos (sucesso, erro) que somem sozinhos. `useToast` funciona mesmo sem o provider
// (vira no-op), assim componentes isolados em testes não precisam montá-lo.
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

export type ToastKind = 'success' | 'error' | 'info';

interface ToastItem {
  id: number;
  kind: ToastKind;
  message: string;
}

interface ToastApi {
  show: (message: string, kind?: ToastKind) => void;
}

const NOOP: ToastApi = { show: () => undefined };
const ToastContext = createContext<ToastApi>(NOOP);

export const TOAST_MS = 5000;

export function useToast(): ToastApi {
  return useContext(ToastContext);
}

const KIND_CLASS: Record<ToastKind, string> = {
  success: 'border-success-fg text-text',
  error: 'border-danger-fg text-danger-fg',
  info: 'border-border text-text',
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setItems((current) => current.filter((item) => item.id !== id));
  }, []);

  const show = useCallback(
    (message: string, kind: ToastKind = 'info') => {
      const id = nextId.current++;
      setItems((current) => [...current.slice(-3), { id, kind, message }]);
      window.setTimeout(() => {
        dismiss(id);
      }, TOAST_MS);
    },
    [dismiss],
  );

  const api = useMemo(() => ({ show }), [show]);
  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        role="region"
        aria-label={t('toast.region')}
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex flex-col gap-2"
      >
        {items.map((item) => (
          <div
            key={item.id}
            role={item.kind === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-center gap-3 rounded-[var(--radius-control)] border bg-surface px-3 py-2 text-sm shadow ${KIND_CLASS[item.kind]}`}
          >
            <span>{item.message}</span>
            <button
              type="button"
              aria-label={t('toast.dismiss')}
              onClick={() => {
                dismiss(item.id);
              }}
              className="rounded px-1 text-muted focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
