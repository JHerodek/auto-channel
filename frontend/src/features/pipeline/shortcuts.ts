import { useEffect, useRef } from 'react';

const TEXT_TARGETS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

/**
 * Sequência de duas teclas (ex.: G e depois P) dentro de uma janela de tempo. Não dispara em
 * campos de texto nem com Ctrl, Alt ou Meta, como o `useHotkey` (F3-T05, passo 5).
 */
export function useChord(first: string, second: string, handler: () => void, windowMs = 1000) {
  const handlerRef = useRef(handler);
  useEffect(() => {
    handlerRef.current = handler;
  }, [handler]);

  useEffect(() => {
    let armedAt: number | null = null;
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const target = event.target as HTMLElement | null;
      if (target && (TEXT_TARGETS.has(target.tagName) || target.isContentEditable)) return;
      if (target instanceof Element && target.closest('[role="dialog"], [aria-modal="true"]'))
        return;
      const key = event.key.toLowerCase();
      const now = Date.now();
      if (key === second && armedAt !== null && now - armedAt <= windowMs) {
        armedAt = null;
        event.preventDefault();
        handlerRef.current();
        return;
      }
      armedAt = key === first ? now : null;
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, [first, second, windowMs]);
}
