// Mapa único de atalhos do editor (F3-T16b, passo 3). A mesma tabela alimenta a ajuda
// (`labelKey` aponta para o catálogo pt-BR) e o manual descreve só o que existe aqui.
export type EditorAction =
  | 'playPause'
  | 'pause'
  | 'play'
  | 'split'
  | 'delete'
  | 'undo'
  | 'redo'
  | 'zoomIn'
  | 'zoomOut'
  | 'frameBack'
  | 'frameForward'
  | 'secondBack'
  | 'secondForward'
  | 'moveBack'
  | 'moveForward'
  | 'trimStartIn'
  | 'trimStartOut'
  | 'trimEndIn'
  | 'trimEndOut';

export interface ShortcutKey {
  /** Valor de `KeyboardEvent.key`, em minúsculas quando for letra. */
  key?: string;
  /** Valor de `KeyboardEvent.code`: para teclas cujo `key` muda com o Shift (`[` vira `{`). */
  code?: string;
  ctrl?: boolean;
  /** `'any'`: vale com ou sem Shift (o `+` do teclado americano exige Shift). */
  shift?: boolean | 'any';
  alt?: boolean;
}

export interface ShortcutDef {
  action: EditorAction;
  keys: ShortcutKey[];
  labelKey: string;
}

export const SHORTCUTS: ShortcutDef[] = [
  { action: 'playPause', keys: [{ key: ' ' }], labelKey: 'editor.shortcut.playPause' },
  { action: 'play', keys: [{ key: 'l' }], labelKey: 'editor.shortcut.play' },
  { action: 'pause', keys: [{ key: 'k' }], labelKey: 'editor.shortcut.pause' },
  {
    action: 'secondBack',
    keys: [{ key: 'j' }, { key: 'ArrowLeft', shift: true }],
    labelKey: 'editor.shortcut.secondBack',
  },
  {
    action: 'secondForward',
    keys: [{ key: 'ArrowRight', shift: true }],
    labelKey: 'editor.shortcut.secondForward',
  },
  { action: 'split', keys: [{ key: 's' }], labelKey: 'editor.shortcut.split' },
  {
    action: 'delete',
    keys: [{ key: 'Delete' }, { key: 'Backspace' }],
    labelKey: 'editor.shortcut.delete',
  },
  { action: 'undo', keys: [{ key: 'z', ctrl: true }], labelKey: 'editor.shortcut.undo' },
  {
    action: 'redo',
    keys: [{ key: 'z', ctrl: true, shift: true }],
    labelKey: 'editor.shortcut.redo',
  },
  {
    action: 'zoomIn',
    keys: [{ key: '+', shift: 'any' }, { code: 'Equal', shift: 'any' }, { code: 'NumpadAdd' }],
    labelKey: 'editor.shortcut.zoomIn',
  },
  {
    action: 'zoomOut',
    keys: [{ key: '-' }, { code: 'Minus' }, { code: 'NumpadSubtract' }],
    labelKey: 'editor.shortcut.zoomOut',
  },
  { action: 'frameBack', keys: [{ key: 'ArrowLeft' }], labelKey: 'editor.shortcut.frameBack' },
  {
    action: 'frameForward',
    keys: [{ key: 'ArrowRight' }],
    labelKey: 'editor.shortcut.frameForward',
  },
  {
    action: 'moveBack',
    keys: [{ key: 'ArrowLeft', alt: true }],
    labelKey: 'editor.shortcut.moveBack',
  },
  {
    action: 'moveForward',
    keys: [{ key: 'ArrowRight', alt: true }],
    labelKey: 'editor.shortcut.moveForward',
  },
  {
    action: 'trimStartIn',
    keys: [{ code: 'BracketLeft', shift: false }],
    labelKey: 'editor.shortcut.trimStartIn',
  },
  {
    action: 'trimStartOut',
    keys: [{ code: 'BracketLeft', shift: true }],
    labelKey: 'editor.shortcut.trimStartOut',
  },
  {
    action: 'trimEndIn',
    keys: [{ code: 'BracketRight', shift: false }],
    labelKey: 'editor.shortcut.trimEndIn',
  },
  {
    action: 'trimEndOut',
    keys: [{ code: 'BracketRight', shift: true }],
    labelKey: 'editor.shortcut.trimEndOut',
  },
];

interface KeyLike {
  key: string;
  code?: string;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
  repeat?: boolean;
}

function matches(event: KeyLike, combo: ShortcutKey): boolean {
  const ctrl = event.ctrlKey || event.metaKey;
  if (ctrl !== Boolean(combo.ctrl) || event.altKey !== Boolean(combo.alt)) return false;
  if (combo.shift !== 'any' && event.shiftKey !== Boolean(combo.shift)) return false;
  if (combo.code !== undefined) return event.code === combo.code;
  return combo.key !== undefined && event.key.toLowerCase() === combo.key.toLowerCase();
}

/**
 * Qual ação o teclado pediu, ou `null`. Ctrl e Cmd contam como o mesmo modificador. Teclas
 * repetidas (segurar a tecla) são ignoradas: uma pressão, uma ação.
 */
export function actionFor(event: KeyLike): EditorAction | null {
  if (event.repeat) return null;
  for (const def of SHORTCUTS) {
    if (def.keys.some((combo) => matches(event, combo))) return def.action;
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

/** Botões e links já usam Espaço e Enter para ativar: o editor não os toma. */
export function isActivatableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.tagName === 'BUTTON' ||
    target.tagName === 'A' ||
    target.getAttribute('role') === 'button' ||
    target.getAttribute('role') === 'slider'
  );
}
