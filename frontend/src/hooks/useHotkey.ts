import { useEffect, useRef } from 'react';

const TEXT_TARGETS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

/** O alvo do evento é um campo de texto, área editável ou está dentro de um diálogo? */
export function isGuardedTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (element && (TEXT_TARGETS.has(element.tagName) || element.isContentEditable)) return true;
  return (
    target instanceof Element && target.closest('[role="dialog"], [aria-modal="true"]') !== null
  );
}

/**
 * Atalho de teclado. Não dispara dentro de campos de texto (digitar `?` é digitar) nem com
 * Ctrl, Alt ou Meta: essas combinações pertencem ao navegador e ao sistema.
 */
export function useHotkey(keys: readonly string[], handler: () => void): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      if (isGuardedTarget(event.target)) return;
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

/**
 * Atalhos com modificadores (editor): o `handler` recebe cada tecla e devolve `true` se a tratou
 * (então o padrão do navegador é cancelado). Usa a mesma guarda de campos e diálogos do
 * `useHotkey` e ignora teclas repetidas (segurar a tecla não repete a ação).
 */
export function useKeyHandler(handler: (event: KeyboardEvent) => boolean): void {
  const ref = useRef(handler);
  useEffect(() => {
    ref.current = handler;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || isGuardedTarget(event.target)) return;
      if (ref.current(event)) event.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, []);
}
