import { render, screen } from '@testing-library/react';

import { App } from './App';

describe('App', () => {
  it('mostra o título do produto', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'Auto-Channel' })).toBeInTheDocument();
  });
});
