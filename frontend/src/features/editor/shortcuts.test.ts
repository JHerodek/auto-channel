import { describe, expect, it } from 'vitest';

import { actionFor, isTypingTarget, SHORTCUTS } from './shortcuts';

function press(
  key: string,
  mods: Partial<Record<'ctrlKey' | 'metaKey' | 'shiftKey' | 'altKey', boolean>> = {},
) {
  return { key, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...mods };
}

describe('actionFor', () => {
  it.each([
    [press(' '), 'playPause'],
    [press('s'), 'split'],
    [press('Delete'), 'delete'],
    [press('Backspace'), 'delete'],
    [press('z', { ctrlKey: true }), 'undo'],
    [press('Z', { metaKey: true, shiftKey: true }), 'redo'],
    [press('ArrowLeft'), 'frameBack'],
    [press('ArrowRight', { altKey: true }), 'moveForward'],
    [press('['), 'trimStartIn'],
    [press('[', { shiftKey: true }), 'trimStartOut'],
  ])('maps %j', (event, action) => {
    expect(actionFor(event)).toBe(action);
  });

  it('returns null for keys without a binding', () => {
    expect(actionFor(press('q'))).toBeNull();
  });

  it('every defined shortcut is reachable through the table', () => {
    for (const def of SHORTCUTS) {
      for (const combo of def.keys) {
        expect(
          actionFor({
            key: combo.key,
            ctrlKey: !!combo.ctrl,
            metaKey: false,
            shiftKey: !!combo.shift,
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
