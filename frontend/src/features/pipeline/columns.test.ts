import { describe, expect, it } from 'vitest';

import { columnOf, groupByColumn } from './columns';

describe('columnOf', () => {
  it.each([
    ['IDEA', 'ideas'],
    ['IDEA_APPROVED', 'ideas'],
    ['SCRIPTING', 'script'],
    ['SCRIPT_REVIEW', 'script'],
    ['PRODUCING', 'production'],
    ['STORYBOARD_REVIEW', 'production'],
    ['REVIEW', 'review'],
    ['SCHEDULED', 'scheduled'],
    ['PUBLISHING', 'scheduled'],
    ['PUBLISHED', 'published'],
    ['EXPORTED', 'published'],
    ['FAILED', 'attention'],
  ])('%s cai na coluna %s', (status, column) => {
    expect(columnOf(status)).toBe(column);
  });

  it('esconde ARCHIVED e estados desconhecidos', () => {
    expect(columnOf('ARCHIVED')).toBeNull();
    expect(columnOf('QUALQUER')).toBeNull();
  });
});

describe('groupByColumn', () => {
  it('agrupa na ordem recebida e deixa de fora o que está arquivado', () => {
    const groups = groupByColumn([
      { id: 'a', status: 'IDEA' },
      { id: 'b', status: 'ARCHIVED' },
      { id: 'c', status: 'IDEA_APPROVED' },
      { id: 'd', status: 'FAILED' },
    ]);
    expect(groups.ideas.map((item) => item.id)).toEqual(['a', 'c']);
    expect(groups.attention.map((item) => item.id)).toEqual(['d']);
    const total = Object.values(groups).reduce((sum, list) => sum + list.length, 0);
    expect(total).toBe(3);
  });
});
