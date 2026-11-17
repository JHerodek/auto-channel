import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { InheritedField } from '@/components/InheritedField';

function Harness() {
  const [overridden, setOverridden] = useState(false);
  return (
    <InheritedField
      id="temperatura"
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
      <input id="temperatura" aria-label="valor" defaultValue="0.5" />
    </InheritedField>
  );
}

describe('InheritedField', () => {
  it('sobrescrever habilita o campo e restaurar volta a travá-lo', async () => {
    render(<Harness />);
    const user = userEvent.setup();
    const input = screen.getByLabelText('valor');

    expect(input).toBeDisabled();
    expect(screen.getByText('Herdado do global')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Sobrescrever' }));
    expect(input).toBeEnabled();

    await user.click(screen.getByRole('button', { name: 'Restaurar herança' }));
    expect(input).toBeDisabled();
  });
});
