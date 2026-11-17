import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { ChapterView } from '@/features/help/ChapterView';
import { HelpPanel } from '@/features/help/HelpPanel';

const CHAPTER = {
  id: 'x',
  title: 'X',
  route: '/x',
  order: 1,
  markdown: [
    '[Outro capítulo](/help/fila)',
    '',
    '[Site externo](https://example.org/doc)',
    '',
    '![logo remoto](https://example.org/logo.png)',
    '',
    '<script>window.__pwned = true</script>',
    '',
    '<a href="javascript:alert(1)">perigo</a>',
  ].join('\n'),
};

function renderChapter() {
  return render(
    <MemoryRouter>
      <ChapterView chapter={CHAPTER} />
    </MemoryRouter>,
  );
}

describe('ChapterView, segurança do manual', () => {
  it('links externos abrem fora do app e sem herdar a janela', () => {
    renderChapter();

    const external = screen.getByRole('link', { name: 'Site externo' });

    expect(external).toHaveAttribute('target', '_blank');
    expect(external).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('links entre capítulos navegam dentro do app, sem abrir outra janela', () => {
    renderChapter();

    const internal = screen.getByRole('link', { name: 'Outro capítulo' });

    expect(internal).toHaveAttribute('href', '/help/fila');
    expect(internal).not.toHaveAttribute('target');
  });

  it('imagem remota não é carregada (o manual funciona offline)', () => {
    const { container } = renderChapter();

    expect(container.querySelector('img')).toBeNull();
  });

  it('script e javascript: não viram HTML nem executam', () => {
    const { container } = renderChapter();

    expect(container.querySelector('script')).toBeNull();
    expect(container.innerHTML).not.toContain('javascript:');
    expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
  });
});

describe('HelpPanel, foco', () => {
  it('abre com o foco em Fechar e devolve o foco ao fechar', () => {
    render(
      <MemoryRouter initialEntries={['/queue']}>
        <button type="button">antes</button>
        <HelpPanel />
      </MemoryRouter>,
    );
    const before = screen.getByRole('button', { name: 'antes' });
    before.focus();

    fireEvent.keyDown(before, { key: 'F1' });
    expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }));

    expect(before).toHaveFocus();
  });

  it('oferece o manual completo, navegando sem recarregar a página', () => {
    render(
      <MemoryRouter initialEntries={['/queue']}>
        <HelpPanel />
      </MemoryRouter>,
    );
    fireEvent.keyDown(window, { key: '?' });

    const link = screen.getByRole('link', { name: 'Abrir o manual completo' });

    expect(link).toHaveAttribute('href', '/help');
  });
});
