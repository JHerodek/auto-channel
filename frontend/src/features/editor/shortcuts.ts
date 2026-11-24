// Mapa único de atalhos do editor (F3-T16b, passo 3). A mesma tabela alimenta a ajuda.
export type EditorAction =
  | 'playPause'
  | 'split'
  | 'delete'
  | 'undo'
  | 'redo'
  | 'zoomIn'
  | 'zoomOut'
  | 'frameBack'
  | 'frameForward'
  | 'moveBack'
  | 'moveForward'
  | 'trimStartIn'
  | 'trimStartOut'
  | 'trimEndIn'
  | 'trimEndOut';

export interface ShortcutKey {
  key: string; // valor de KeyboardEvent.key, em minúsculas quando for letra
  ctrl?: boolean;
  shift?: boolean;
  alt?: boolean;
}

export interface ShortcutDef {
  action: EditorAction;
  keys: ShortcutKey[];
  label: string; // texto para a ajuda, em pt-BR
}

export const SHORTCUTS: ShortcutDef[] = [
  { action: 'playPause', keys: [{ key: ' ' }], label: 'Espaço: tocar ou pausar' },
  { action: 'split', keys: [{ key: 's' }], label: 'S: dividir o clipe no cursor' },
  {
    action: 'delete',
    keys: [{ key: 'Delete' }, { key: 'Backspace' }],
    label: 'Delete: excluir o clipe (fecha o buraco)',
  },
  { action: 'undo', keys: [{ key: 'z', ctrl: true }], label: 'Ctrl+Z: desfazer' },
  { action: 'redo', keys: [{ key: 'z', ctrl: true, shift: true }], label: 'Ctrl+Shift+Z: refazer' },
  { action: 'zoomIn', keys: [{ key: '+' }, { key: '=' }], label: '+: aproximar a timeline' },
  { action: 'zoomOut', keys: [{ key: '-' }], label: '−: afastar a timeline' },
  { action: 'frameBack', keys: [{ key: 'ArrowLeft' }], label: '←: voltar um quadro' },
  { action: 'frameForward', keys: [{ key: 'ArrowRight' }], label: '→: avançar um quadro' },
  {
    action: 'moveBack',
    keys: [{ key: 'ArrowLeft', alt: true }],
    label: 'Alt+←: mover o clipe para a esquerda',
  },
  {
    action: 'moveForward',
    keys: [{ key: 'ArrowRight', alt: true }],
    label: 'Alt+→: mover o clipe para a direita',
  },
  { action: 'trimStartIn', keys: [{ key: '[' }], label: '[: aparar o início em 1 quadro' },
  {
    action: 'trimStartOut',
    keys: [{ key: '[', shift: true }],
    label: 'Shift+[: aparar o início em 1 segundo',
  },
  { action: 'trimEndIn', keys: [{ key: ']' }], label: ']: aparar o fim em 1 quadro' },
  {
    action: 'trimEndOut',
    keys: [{ key: ']', shift: true }],
    label: 'Shift+]: aparar o fim em 1 segundo',
  },
];

interface KeyLike {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
}

/** Qual ação o teclado pediu, ou `null`. Ctrl e Cmd contam como o mesmo modificador. */
export function actionFor(event: KeyLike): EditorAction | null {
  const ctrl = event.ctrlKey || event.metaKey;
  for (const def of SHORTCUTS) {
    for (const combo of def.keys) {
      if (
        event.key.toLowerCase() === combo.key.toLowerCase() &&
        ctrl === Boolean(combo.ctrl) &&
        event.shiftKey === Boolean(combo.shift) &&
        event.altKey === Boolean(combo.alt)
      ) {
        return def.action;
      }
    }
  }
  return null;
}

/** Em campos de texto os atalhos ficam desligados (o usuário está digitando). */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  const editable = target.getAttribute('contenteditable');
  return (
    tag === 'INPUT' ||
    tag === 'TEXTAREA' ||
    tag === 'SELECT' ||
    (editable !== null && editable !== 'false')
  );
}
