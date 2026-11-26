import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import PipelineRedirect from './PipelineRedirect';

describe('PipelineRedirect', () => {
  it('sends /p/:slug to the pipeline screen of the same project', () => {
    render(
      <MemoryRouter initialEntries={['/p/canal']}>
        <Routes>
          <Route path="/p/:slug" element={<PipelineRedirect />} />
          <Route path="/p/:slug/pipeline" element={<p>Esteira do canal</p>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText('Esteira do canal')).toBeInTheDocument();
  });
});
