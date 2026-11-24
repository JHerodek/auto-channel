import { describe, expect, it } from 'vitest';

import { t } from '@/lib/i18n';

import { actionFor, isActivatableTarget, isTypingTarget, SHORTCUTS } from './shortcuts';

function press(
  key: string,
  mods: Partial<
    Record<'ctrlKey' | 'metaKey' | 'shiftKey' | 'altKey' | 'repeat', boolean> & { code: string }
  > = {},
) {
  return { key, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...mods };
}

describe('actionFor', () => {
  it.each([
    [press(' '), 'playPause'],
    [press('l'), 'play'],
    [press('k'), 'pause'],
    [press('j'), 'secondBack'],
    [press('s'), 'split'],
    [press('Delete'), 'delete'],
    [press('Backspace'), 'delete'],
    [press('z', { ctrlKey: true }), 'undo'],
    [press('Z', { metaKey: true, shiftKey: true }), 'redo'],
    [press('ArrowLeft'), 'frameBack'],
    [press('ArrowRight', { shiftKey: true }), 'secondForward'],
    [press('ArrowLeft', { shiftKey: true }), 'secondBack'],
    [press('ArrowRight', { altKey: true }), 'moveForward'],
    [press('+', { shiftKey: true, code: 'Equal' }), 'zoomIn'],
    [press('=', { code: 'Equal' }), 'zoomIn'],
    [press('-', { code: 'Minus' }), 'zoomOut'],
    // Com o Shift, `key` vira `{` / `}`: o atalho compara a tecla física.
    [press('[', { code: 'BracketLeft' }), 'trimStartIn'],
    [press('{', { code: 'BracketLeft', shiftKey: true }), 'trimStartOut'],
    [press(']', { code: 'BracketRight' }), 'trimEndIn'],
    [press('}', { code: 'BracketRight', shiftKey: true }), 'trimEndOut'],
  ])('maps %j', (event, action) => {
    expect(actionFor(event)).toBe(action);
  });

  it('returns null for keys without a binding', () => {
    expect(actionFor(press('q'))).toBeNull();
  });

  it('ignores repeated key events', () => {
    expect(actionFor(press('s', { repeat: true }))).toBeNull();
  });

  it('every defined shortcut is reachable through the table and has a label', () => {
    for (const def of SHORTCUTS) {
      expect(t(def.labelKey)).not.toBe(def.labelKey);
      for (const combo of def.keys) {
        expect(
          actionFor({
            key: combo.key ?? '',
            ...(combo.code !== undefined ? { code: combo.code } : {}),
            ctrlKey: !!combo.ctrl,
            metaKey: false,
            shiftKey: combo.shift === true,
            altKey: !!combo.alt,
          }),
        ).toBe(def.action);
      }
    }
  });
});

describe('isTypingTarget', () => {
  it('is true for text fields and false for the timeline itself', () => {
    const input = document.createElement('input');
    const div = document.createElement('div');
    expect(isTypingTarget(input)).toBe(true);
    expect(isTypingTarget(div)).toBe(false);
    expect(isTypingTarget(null)).toBe(false);
  });
});

describe('isActivatableTarget', () => {
  it('is true for buttons and role=button, false for plain containers', () => {
    const button = document.createElement('button');
    const block = document.createElement('div');
    block.setAttribute('role', 'button');
    expect(isActivatableTarget(button)).toBe(true);
    expect(isActivatableTarget(block)).toBe(true);
    expect(isActivatableTarget(document.createElement('div'))).toBe(false);
  });
});
