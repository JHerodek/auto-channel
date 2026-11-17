import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { InheritedField } from '@/components/InheritedField';

function Harness() {
  const [overridden, setOverridden] = useState(false);
  return (
    <InheritedField
      label="Temperatura"
      origin="global"
      overridden={overridden}
      onOverride={() => {
        setOverridden(true);
      }}
      onRestore={() => {
        setOverridden(false);
      }}
    >
      <input aria-label="temperatura" />
    </InheritedField>
  );
}

describe('InheritedField', () => {
  it('mostra o selo de herança e desabilita o campo enquanto herdado', () => {
    render(<Harness />);

    expect(screen.getByText('Herdado do global')).toBeInTheDocument();
    expect(screen.getByLabelText('temperatura')).toBeDisabled();
  });

  it('Sobrescrever habilita o campo e Restaurar herança o desabilita de novo', () => {
    render(<Harness />);

    fireEvent.click(screen.getByRole('button', { name: /Sobrescrever/ }));
    expect(screen.getByLabelText('temperatura')).toBeEnabled();
    expect(screen.getByText('Sobrescrito neste projeto')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Restaurar herança/ }));
    expect(screen.getByLabelText('temperatura')).toBeDisabled();
  });
});
