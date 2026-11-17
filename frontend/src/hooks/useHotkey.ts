import { useEffect } from 'react';

const TEXT_TARGETS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

/** Atalho de teclado que ignora digitação: não dispara dentro de campos de texto. */
export function useHotkey(keys: string[], handler: () => void): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (TEXT_TARGETS.has(target.tagName) || target.isContentEditable)) return;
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
