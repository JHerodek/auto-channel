import { useEffect } from 'react';

const TEXT_TARGETS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

/**
 * Atalho de teclado. Não dispara dentro de campos de texto (digitar `?` é digitar) nem com
 * Ctrl, Alt ou Meta: essas combinações pertencem ao navegador e ao sistema.
 */
export function useHotkey(keys: readonly string[], handler: () => void): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const target = event.target as HTMLElement | null;
      if (target && (TEXT_TARGETS.has(target.tagName) || target.isContentEditable)) return;
      if (target instanceof Element && target.closest('[role="dialog"], [aria-modal="true"]'))
        return;
      if (keys.includes(event.key)) {
        event.preventDefault();
        handler();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, [keys, handler]);
}
