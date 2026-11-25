// Abre um `<dialog>` como modal nativo (foco preso, Esc fecha) e avisa quem o montou ao fechar.
import { useEffect, useRef } from 'react';
import type { RefObject } from 'react';

/**
 * O gatilho é o elemento focado ao abrir; ao desmontar, o foco volta para ele. Sem `showModal`
 * (jsdom), liga só o atributo `open`; o navegador real sempre usa a API nativa.
 *
 * A limpeza do efeito NÃO chama `dialog.close()`: no `StrictMode` (desenvolvimento) o efeito roda,
 * limpa e roda de novo sobre o mesmo elemento, e um `close()` na limpeza dispararia o evento
 * `close` depois de o ouvinte novo existir, o que fecharia o diálogo recém-aberto. Ao desmontar de
 * verdade, o elemento sai do documento e o modal some junto.
 */
export function useModalDialog(onClose: () => void): RefObject<HTMLDialogElement> {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  // Guardado em ref: o pai passa uma função nova a cada render e não deve reabrir o diálogo.
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    // Só na primeira vez: no segundo efeito do StrictMode o foco já está dentro do diálogo.
    openerRef.current ??= document.activeElement as HTMLElement | null;
    const handleClose = () => {
      onCloseRef.current();
    };
    dialog.addEventListener('close', handleClose);
    if (!dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    }
    return () => {
      dialog.removeEventListener('close', handleClose);
      // Desmontagem de verdade (e não a repetição do StrictMode): o elemento saiu do documento.
      setTimeout(() => {
        if (!dialog.isConnected) openerRef.current?.focus();
      }, 0);
    };
  }, []);

  return dialogRef;
}
