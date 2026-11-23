import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import type { DragEndEvent } from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import type { KeyboardEvent, ReactNode } from 'react';

import { COLUMN_IDS, groupByColumn } from './columns';
import type { ColumnId } from './columns';
import { dropOutcome } from './dropRules';
import type { Transition } from './dropRules';
import { ProductionCard } from './ProductionCard';
import type { CardAction, ProductionRow, RunningJob } from './ProductionCard';
import { t } from '@/lib/i18n';

interface Props {
  productions: ProductionRow[];
  slug: string;
  jobsByProduction: Map<string, RunningJob>;
  busy: boolean;
  transitions: readonly Transition[];
  onAction: (action: CardAction, production: ProductionRow) => void;
  /** Soltou num destino válido: a tela chama o endpoint e espera a resposta (sem atualização otimista). */
  onMove: (production: ProductionRow, event: string) => void;
  /** Soltou num destino recusado: a tela mostra o motivo. */
  onRejected: (reason: string) => void;
}

function fill(template: string, values: Record<string, string>): string {
  return Object.entries(values).reduce(
    (text, [key, value]) => text.replace(`{${key}}`, value),
    template,
  );
}

/** Cartão arrastável: a alça é um botão próprio, então o teclado (Espaço) e o ponteiro funcionam sem conflito com os botões do cartão. */
function DraggableCard({
  production,
  children,
}: {
  production: ProductionRow;
  children: ReactNode;
}) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, isDragging } =
    useDraggable({
      id: production.id,
    });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Translate.toString(transform), opacity: isDragging ? 0.6 : 1 }}
      className="flex items-start gap-2"
    >
      <button
        type="button"
        ref={setActivatorNodeRef}
        aria-label={fill(t('pipeline.dnd.handle'), { title: production.working_title })}
        className="mt-3 rounded-md border border-border px-1.5 text-muted"
        {...attributes}
        {...listeners}
      >
        <span aria-hidden="true">⠿</span>
      </button>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

function KanbanColumnView({
  column,
  count,
  children,
}: {
  column: ColumnId;
  count: number;
  children: ReactNode;
}) {
  const heading = `pipeline-column-${column}`;
  const { setNodeRef, isOver } = useDroppable({ id: column });
  return (
    <section aria-labelledby={heading} className="min-w-[14rem] space-y-2">
      <h2 id={heading} className="flex items-center justify-between font-semibold">
        <span>{t(`pipeline.column.${column}`)}</span>
        <span className="text-sm text-muted">
          <span className="sr-only">{t('pipeline.count')}: </span>
          {count}
        </span>
      </h2>
      <div
        ref={setNodeRef}
        className={
          isOver
            ? 'min-h-16 space-y-2 rounded-[var(--radius-control)] border-2 border-dashed border-accent p-1'
            : 'min-h-16 space-y-2 rounded-[var(--radius-control)] p-1'
        }
      >
        {children}
      </div>
    </section>
  );
}

/** Esteira: colunas por estado, arrastar com validação pela máquina de estados, teclado e leitor de tela. */
export function KanbanBoard({
  productions,
  slug,
  jobsByProduction,
  busy,
  transitions,
  onAction,
  onMove,
  onRejected,
}: Props) {
  const groups = groupByColumn(productions);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor),
  );

  function handleDragEnd(event: DragEndEvent) {
    if (!event.over) return;
    const production = productions.find((item) => item.id === String(event.active.id));
    if (!production) return;
    const outcome = dropOutcome(production.status, event.over.id as ColumnId, transitions);
    if (outcome.type === 'move') onMove(production, outcome.event);
    else onRejected(outcome.reason);
  }

  function announce(
    id: string | number | undefined,
    over: { id: string | number } | null | undefined,
    verb: string,
  ) {
    const production = productions.find((item) => item.id === String(id));
    const title = production?.working_title ?? '';
    if (verb === 'end' && production && over) {
      // Solto numa coluna recusada: o leitor de tela ouve o motivo, não "solto na coluna".
      const outcome = dropOutcome(production.status, over.id as ColumnId, transitions);
      if (outcome.type === 'rejected') {
        return fill(t('pipeline.dnd.rejected'), { title, reason: outcome.reason });
      }
    }
    const column = over ? t(`pipeline.column.${String(over.id)}`) : '';
    return fill(t(`pipeline.dnd.${verb}`), { title, column });
  }

  function moveFocus(event: KeyboardEvent<HTMLDivElement>) {
    const keys = ['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp'];
    if (!keys.includes(event.key)) return;
    const cards = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('[data-card]'));
    const current = cards.indexOf(document.activeElement as HTMLElement);
    if (current === -1) return;
    event.preventDefault();
    const step = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1;
    const next = cards[(current + step + cards.length) % cards.length];
    next?.focus();
  }

  return (
    <DndContext
      sensors={sensors}
      onDragEnd={handleDragEnd}
      accessibility={{
        screenReaderInstructions: { draggable: t('pipeline.dnd.instructions') },
        announcements: {
          onDragStart: ({ active }) => announce(active.id, null, 'start'),
          onDragOver: ({ active, over }) => announce(active.id, over, 'over'),
          onDragEnd: ({ active, over }) => announce(active.id, over, 'end'),
          onDragCancel: ({ active }) => announce(active.id, null, 'cancel'),
        },
      }}
    >
      {/* `tabIndex` + nome: a região rolável precisa ser alcançável pelo teclado, mesmo com a esteira vazia. */}
      <div
        role="region"
        aria-label={t('pipeline.board')}
        tabIndex={0}
        className="grid gap-4 overflow-x-auto md:grid-cols-4 xl:grid-cols-7"
        onKeyDown={moveFocus}
      >
        {COLUMN_IDS.map((column: ColumnId) => {
          const items = groups[column];
          return (
            <KanbanColumnView key={column} column={column} count={items.length}>
              {items.map((production) => (
                <DraggableCard key={production.id} production={production}>
                  <ProductionCard
                    production={production}
                    slug={slug}
                    job={jobsByProduction.get(production.id) ?? null}
                    busy={busy}
                    onAction={onAction}
                  />
                </DraggableCard>
              ))}
            </KanbanColumnView>
          );
        })}
      </div>
    </DndContext>
  );
}
