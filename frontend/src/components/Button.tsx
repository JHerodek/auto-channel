import type { ButtonHTMLAttributes } from 'react';

type Variant = 'primary' | 'secondary';

const BASE =
  'rounded-[var(--radius-control)] px-3 py-1.5 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50';
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-accent font-semibold text-on-accent',
  secondary: 'border border-border bg-surface text-text hover:bg-surface-2',
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
}

/** Botão do projeto: tokens de cor, foco visível e `type="button"` por padrão (não envia formulários sem querer). */
export function Button({
  variant = 'secondary',
  className,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type === 'submit' ? 'submit' : 'button'}
      className={`${BASE} ${VARIANTS[variant]}${className ? ` ${className}` : ''}`}
      {...rest}
    />
  );
}
