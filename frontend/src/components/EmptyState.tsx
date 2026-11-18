import type { ReactNode } from 'react';

interface EmptyStateProps {
  title: string;
  description?: string;
  action?: { label: string; onClick: () => void };
  icon?: ReactNode;
}

/** Estado vazio: texto e no máximo uma ação. */
export function EmptyState({ title, description, action, icon }: EmptyStateProps) {
  return (
    <section className="flex flex-col items-start gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-6">
      {icon ? <div aria-hidden="true">{icon}</div> : null}
      <h2 className="text-lg font-semibold text-text">{title}</h2>
      {description ? <p className="text-muted">{description}</p> : null}
      {action ? (
        <button
          type="button"
          onClick={action.onClick}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-on-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          {action.label}
        </button>
      ) : null}
    </section>
  );
}
