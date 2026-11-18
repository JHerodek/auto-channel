import { t } from '@/lib/i18n';

import { LIMIT_FIELDS } from './draft';

/** Rótulo traduzido de um campo de configuração; sem tradução, usa o nome técnico. */
export function fieldLabel(key: string): string {
  const label = t(`settings.field.${key}`);
  return label === `settings.field.${key}` ? key : label;
}

/** Ajuda curta de um campo, quando existe tradução `settings.help.<campo>`. */
function fieldHelp(key: string): string | null {
  const help = t(`settings.help.${key}`);
  return help === `settings.help.${key}` ? null : help;
}

interface FieldInputProps {
  id: string;
  name: string;
  /** Valor atual, só para decidir o tipo do controle (número, booleano ou texto). */
  reference: unknown;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  disabled?: boolean;
  error?: string | undefined;
  /** Mostra o rótulo visível (formulário global) ou só o nome acessível (herança por campo). */
  showLabel?: boolean;
  /** Valores aceitos, quando o campo é uma enumeração: vira uma lista de escolha. */
  options?: readonly string[] | undefined;
}

const CONTROL =
  'w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 disabled:opacity-60';

/** Controle de um campo de configuração, tipado pelo valor de referência. */
export function FieldInput({
  id,
  name,
  reference,
  value,
  onChange,
  disabled = false,
  error,
  showLabel = true,
  options,
}: FieldInputProps) {
  const label = fieldLabel(name);
  const isLimit = LIMIT_FIELDS.has(name);
  const help = fieldHelp(name);
  const describedBy =
    [error ? `${id}-error` : null, help ? `${id}-help` : null].filter(Boolean).join(' ') ||
    undefined;
  const errorText = error ? (
    <p id={`${id}-error`} role="alert" className="text-xs text-danger-fg">
      {error}
    </p>
  ) : null;

  if (typeof reference === 'boolean') {
    return (
      <div className="flex items-center gap-2 text-sm">
        <input
          id={id}
          type="checkbox"
          checked={Boolean(value)}
          disabled={disabled}
          aria-label={showLabel ? undefined : label}
          onChange={(event) => {
            onChange(event.target.checked);
          }}
        />
        {showLabel && <label htmlFor={id}>{label}</label>}
      </div>
    );
  }
  if (options) {
    return (
      <div className="space-y-1 text-sm">
        {showLabel && (
          <label htmlFor={id} className="block font-medium">
            {label}
          </label>
        )}
        <select
          id={id}
          value={String(value)}
          disabled={disabled}
          aria-label={showLabel ? undefined : label}
          onChange={(event) => {
            onChange(event.target.value);
          }}
          className={CONTROL}
        >
          {[...new Set([String(value), ...options])].map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
        {errorText}
      </div>
    );
  }
  return (
    <div className="space-y-1 text-sm">
      {showLabel && (
        <label htmlFor={id} className="block font-medium">
          {label}
        </label>
      )}
      <input
        id={id}
        type={isLimit || typeof reference === 'number' ? 'number' : 'text'}
        step={isLimit ? 1 : typeof reference === 'number' ? 'any' : undefined}
        min={isLimit ? 1 : undefined}
        placeholder={isLimit ? t('settings.noLimit') : undefined}
        value={String(value)}
        disabled={disabled}
        aria-label={showLabel ? undefined : label}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        onChange={(event) => {
          onChange(event.target.value);
        }}
        className={CONTROL}
      />
      {help && (
        <p id={`${id}-help`} className="text-xs text-muted">
          {help}
        </p>
      )}
      {errorText}
    </div>
  );
}
