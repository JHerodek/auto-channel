import { useSyncExternalStore } from 'react';

/**
 * Estado "a API pediu o token da instância" (só dev). Fica fora da árvore de componentes:
 * um 401 que chega antes do layout montar não se perde.
 */
let required = false;
const listeners = new Set<() => void>();

function notify(): void {
  listeners.forEach((listener) => {
    listener();
  });
}

export function markTokenRequired(): void {
  if (required) return;
  required = true;
  notify();
}

export function clearTokenRequired(): void {
  if (!required) return;
  required = false;
  notify();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useTokenRequired(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => required,
    () => false,
  );
}
