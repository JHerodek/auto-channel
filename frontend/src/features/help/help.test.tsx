import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import HelpPage from '@/features/help/HelpPage';
import { HelpPanel } from '@/features/help/HelpPanel';
import { chapterForPath, searchChapters } from '@/features/help/useManual';

describe('manual', () => {
  it('a busca offline encontra o capítulo da fila', () => {
    expect(searchChapters('fila').map((hit) => hit.id)).toContain('fila');
  });

  it('sem capítulo próprio, cai no capítulo da raiz (rota "/")', () => {
    expect(chapterForPath('/p/canal/dashboard')?.id).toBe('visao-geral');
  });

  it.each([
    ['/p/canal/pipeline', 'esteira'],
    ['/p/canal/ideas', 'ideias'],
    ['/p/canal/productions/abc-123', 'producao'],
    ['/p/canal/settings/voice', 'ajustes-do-projeto'],
    ['/p/canal/analytics', 'analytics'],
    ['/p/canal/strategy', 'estrategia'],
    ['/p/canal/strategy/hooks', 'estrategia'],
    ['/p/canal/strategy/monetization', 'estrategia'],
    ['/p/canal/revenue', 'receita'],
    ['/queue', 'fila'],
  ])('a tela %s abre o capítulo %s (segmentos :param casam com qualquer valor)', (path, id) => {
    expect(chapterForPath(path)?.id).toBe(id);
  });

  it('um parâmetro vazio não casa: /p/canal/productions/ fica no capítulo da raiz', () => {
    expect(chapterForPath('/p/canal/productions/')?.id).toBe('visao-geral');
  });

  it('o capítulo da fila é escolhido para /queue', () => {
    expect(chapterForPath('/queue')?.id).toBe('fila');
  });

  it('um Markdown com <script> não executa nem vira HTML', () => {
    const { container } = render(
      <MemoryRouter initialEntries={['/help/fila']}>
        <Routes>
          <Route path="/help/:capitulo" element={<HelpPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(container.querySelector('script')).toBeNull();
  });
});

describe('painel de ajuda (? e F1)', () => {
  afterEach(() => {
    document.body.innerHTML = '';
  });

  it('? abre o capítulo da tela atual e Esc fecha', () => {
    render(
      <MemoryRouter initialEntries={['/queue']}>
        <HelpPanel />
      </MemoryRouter>,
    );
    fireEvent.keyDown(window, { key: '?' });

    expect(screen.getByRole('complementary', { name: 'Ajuda desta tela' })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('complementary')).toBeNull();
  });

  it('digitar ? dentro de um campo de texto não abre a ajuda', () => {
    render(
      <MemoryRouter initialEntries={['/queue']}>
        <input aria-label="campo" />
        <HelpPanel />
      </MemoryRouter>,
    );
    const input = screen.getByLabelText('campo');
    fireEvent.keyDown(input, { key: '?' });

    expect(screen.queryByRole('complementary')).toBeNull();
  });
});

describe('HelpPage, busca e tour', () => {
  it('busca no manual mostra os capítulos encontrados e avisa quando não há nada', () => {
    render(
      <MemoryRouter initialEntries={['/help/fila']}>
        <Routes>
          <Route path="/help/:capitulo" element={<HelpPage />} />
        </Routes>
      </MemoryRouter>,
    );
    const search = screen.getByRole('searchbox', { name: 'Buscar no manual' });

    fireEvent.change(search, { target: { value: 'fila' } });
    const results = screen.getByRole('list', { name: 'Resultados da busca' });
    expect(results.querySelectorAll('a').length).toBeGreaterThan(0);

    fireEvent.change(search, { target: { value: 'zqwxjvkpl' } });
    expect(screen.getByText('Nada encontrado.')).toBeInTheDocument();
  });

  it('o botão Refazer tour dispara o evento que inicia o tour', () => {
    const started = vi.fn();
    window.addEventListener('ac:tour-start', started);
    render(
      <MemoryRouter initialEntries={['/help/fila']}>
        <Routes>
          <Route path="/help/:capitulo" element={<HelpPage />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Refazer tour' }));

    expect(started).toHaveBeenCalledTimes(1);
    window.removeEventListener('ac:tour-start', started);
  });
});
