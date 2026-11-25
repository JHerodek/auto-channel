import { DndContext, useDraggable, useDroppable } from '@dnd-kit/core';
import type { DragEndEvent } from '@dnd-kit/core';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { zonedToUtc } from '@/lib/zoned';

import {
  dayKey,
  monthGrid,
  monthRange,
  rescheduleTo,
  timeLabel,
  yearMonthOf,
} from './calendarMath';

const CALENDAR_PATH = '/api/v1/projects/{project_id}/calendar';
const PUBLICATION_PATH = '/api/v1/projects/{project_id}/publications/{publication_id}';

interface CalendarItem {
  publication_id: string;
  production_id: string;
  title: string;
  status: string;
  scheduled_at: string;
  platform: string;
}

interface PendingMove {
  item: CalendarItem;
  targetIso: string;
  targetLabel: string;
}

// A semana começa na segunda-feira (a grade em `monthGrid` segue a mesma ordem).
const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;

/** Chip de uma publicação: arrastável, com estado em ícone e texto. */
function Chip({
  item,
  timeZone,
  onReschedule,
}: {
  item: CalendarItem;
  timeZone: string;
  onReschedule: (item: CalendarItem) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: item.publication_id,
    data: { item },
  });
  return (
    <div
      ref={setNodeRef}
      style={{
        transform: transform
          ? `translate(${String(transform.x)}px, ${String(transform.y)}px)`
          : undefined,
        opacity: isDragging ? 0.6 : 1,
      }}
      className="flex items-center gap-1 rounded-md border border-border bg-surface-2 px-1 py-0.5 text-xs"
    >
      <button
        type="button"
        aria-label={t('calendar.dragHandle').replace('{title}', item.title)}
        className="px-0.5 text-muted"
        {...attributes}
        {...listeners}
      >
        <span aria-hidden="true">⠿</span>
      </button>
      <span className="shrink-0 text-muted">{t(`calendar.status.${item.status}`)}</span>
      <span className="min-w-0 flex-1 truncate">
        {timeLabel(item.scheduled_at, timeZone)} {item.title}
      </span>
      <button
        type="button"
        aria-label={t('calendar.rescheduleItem').replace('{title}', item.title)}
        onClick={() => {
          onReschedule(item);
        }}
        className="px-1 text-muted hover:text-text"
      >
        {t('calendar.reschedule')}
      </button>
    </div>
  );
}

/** Célula de um dia: alvo de soltura e botão focável (setas navegam, Enter seleciona). */
function DayCell({
  day,
  inMonth,
  isToday,
  selected,
  items,
  timeZone,
  onSelect,
  onReschedule,
}: {
  day: string;
  inMonth: boolean;
  isToday: boolean;
  selected: boolean;
  items: CalendarItem[];
  timeZone: string;
  onSelect: (day: string) => void;
  onReschedule: (item: CalendarItem) => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: day });
  const dayNumber = Number(day.slice(8, 10));
  return (
    <div
      ref={setNodeRef}
      role="gridcell"
      aria-selected={selected}
      className={[
        'flex min-h-24 flex-col gap-1 rounded-md border p-1',
        isOver ? 'border-accent' : 'border-border',
        inMonth ? 'bg-surface' : 'bg-bg text-muted',
      ].join(' ')}
    >
      <button
        type="button"
        data-day={day}
        aria-label={`${String(dayNumber)} · ${String(items.length)} ${t('calendar.items')}`}
        onClick={() => {
          onSelect(day);
        }}
        className={isToday ? 'w-fit rounded px-1 font-semibold underline' : 'w-fit rounded px-1'}
      >
        {dayNumber}
      </button>
      {items.map((item) => (
        <Chip
          key={item.publication_id}
          item={item}
          timeZone={timeZone}
          onReschedule={onReschedule}
        />
      ))}
    </div>
  );
}

/** Calendário editorial (rota /p/:slug/calendar): grade mensal, arrastar e reagendar por teclado. */
export default function CalendarPage() {
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const timeZone = project?.timezone ?? 'UTC';

  // "Hoje" e o mês inicial seguem o fuso do projeto (não o UTC do navegador).
  const todayKey = dayKey(new Date().toISOString(), timeZone);
  const [shownMonth, setShownMonth] = useState<{ year: number; month: number } | null>(null);
  const { year, month } = shownMonth ?? yearMonthOf(todayKey);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [view, setView] = useState<'month' | 'week'>('month');
  const [pending, setPending] = useState<PendingMove | null>(null);
  const [rescheduling, setRescheduling] = useState<CalendarItem | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const range = monthRange(year, month);
  const calendar = api.useQuery(
    'get',
    CALENDAR_PATH,
    { params: { path: { project_id: projectId }, query: { from: range.from, to: range.to } } },
    { enabled: projectId !== '' },
  );
  const reschedule = api.useMutation('patch', PUBLICATION_PATH, {
    onSuccess: () => {
      toast.show(t('calendar.reschedule.done'), 'success');
      setPending(null);
      setRescheduling(null);
      void queryClient.invalidateQueries({ queryKey: ['get', CALENDAR_PATH] });
    },
    onError: (error) => {
      setPending(null);
      setFailure(errorTitle(error));
    },
  });

  const itemsByDay = useMemo(() => {
    const map = new Map<string, CalendarItem[]>();
    for (const item of (calendar.data?.items ?? []) as CalendarItem[]) {
      const key = dayKey(item.scheduled_at, timeZone);
      map.set(key, [...(map.get(key) ?? []), item]);
    }
    return map;
  }, [calendar.data, timeZone]);

  if (projects.isError || calendar.isError) {
    return (
      <QueryError message={t('calendar.loadFailed')} onRetry={() => void calendar.refetch()} />
    );
  }
  // Sem o fuso do projeto, os horários sairiam em UTC: espera a lista de projetos.
  if (projects.isPending) {
    return (
      <section className="space-y-4 p-4">
        <h1 className="text-2xl font-semibold">{t('calendar.title')}</h1>
        <Skeleton rows={6} label={t('calendar.loading')} />
      </section>
    );
  }

  const days = monthGrid(year, month);
  const weeks = Array.from({ length: 6 }, (_, index) => days.slice(index * 7, index * 7 + 7));
  // Vista Semana: a semana do dia selecionado (ou de hoje), com as janelas sugeridas acima.
  const anchor = selectedDay ?? todayKey;
  const weekOfAnchor = weeks.find((week) => week.includes(anchor)) ?? weeks[0] ?? [];
  const shownWeeks = view === 'week' ? [weekOfAnchor] : weeks;
  const windows = calendar.data?.suggested_windows ?? [];

  function shiftMonth(delta: number) {
    const next = new Date(Date.UTC(year, month - 1 + delta, 1));
    setShownMonth({ year: next.getUTCFullYear(), month: next.getUTCMonth() + 1 });
  }

  function handleDragEnd(event: DragEndEvent) {
    const item = (event.active.data.current as { item?: CalendarItem } | undefined)?.item;
    if (!item || !event.over) return;
    const target = String(event.over.id);
    if (dayKey(item.scheduled_at, timeZone) === target) return;
    askMove(item, rescheduleTo(item.scheduled_at, target, timeZone), target);
  }

  function askMove(item: CalendarItem, targetIso: string, targetDay: string) {
    setFailure(null);
    if (new Date(targetIso).getTime() <= Date.now()) {
      setFailure(t('calendar.pastDate'));
      return;
    }
    setPending({ item, targetIso, targetLabel: targetDay });
  }

  function submitReschedule(event: FormEvent<HTMLFormElement>, item: CalendarItem) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const date = formText(form, 'date');
    const time = formText(form, 'time');
    if (date === '' || time === '') return;
    askMove(item, zonedToUtc(`${date}T${time}`, timeZone).toISOString(), date);
  }

  function onGridKey(event: KeyboardEvent<HTMLDivElement>) {
    const keys: Record<string, number> = {
      ArrowRight: 1,
      ArrowLeft: -1,
      ArrowDown: 7,
      ArrowUp: -7,
    };
    const step = keys[event.key];
    if (step === undefined) return;
    const buttons = Array.from(
      event.currentTarget.querySelectorAll<HTMLButtonElement>('[data-day]'),
    );
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (index === -1) return;
    event.preventDefault();
    buttons[Math.min(Math.max(index + step, 0), buttons.length - 1)]?.focus();
  }

  return (
    <section className="space-y-4 p-4" aria-labelledby="calendar-title">
      <header className="flex flex-wrap items-center gap-2">
        <h1 id="calendar-title" className="text-2xl font-semibold">
          {t('calendar.title')}
        </h1>
        <p className="text-sm text-muted">
          {t('calendar.timezone').replace('{timezone}', timeZone)}
        </p>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div role="group" aria-label={t('calendar.view.label')} className="flex gap-1">
            <button
              type="button"
              aria-pressed={view === 'month'}
              onClick={() => {
                setView('month');
              }}
            >
              {t('calendar.view.month')}
            </button>
            <button
              type="button"
              aria-pressed={view === 'week'}
              onClick={() => {
                setView('week');
              }}
            >
              {t('calendar.view.week')}
            </button>
          </div>
          <button
            type="button"
            onClick={() => {
              shiftMonth(-1);
            }}
          >
            {t('calendar.prev')}
          </button>
          <span aria-live="polite" className="min-w-40 text-center">
            {new Intl.DateTimeFormat('pt-BR', {
              month: 'long',
              year: 'numeric',
              timeZone: 'UTC',
            }).format(new Date(Date.UTC(year, month - 1, 1)))}
          </span>
          <button
            type="button"
            onClick={() => {
              shiftMonth(1);
            }}
          >
            {t('calendar.next')}
          </button>
        </div>
      </header>

      {failure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {failure}
        </p>
      ) : null}

      {view === 'week' ? (
        <div className="flex flex-wrap gap-2 text-sm" aria-label={t('calendar.windows')}>
          {windows.map((slot) => (
            <span
              key={`${slot.start ?? ''}-${slot.end ?? ''}`}
              className="rounded-md bg-surface-2 px-2 py-1 text-text"
            >
              {t('calendar.window')
                .replace('{start}', slot.start ?? '')
                .replace('{end}', slot.end ?? '')}
            </span>
          ))}
        </div>
      ) : null}

      {calendar.data && calendar.data.items.length === 0 ? (
        <EmptyState
          title={t('calendar.empty.title')}
          description={t('calendar.empty.description')}
          action={{
            label: t('calendar.empty.action'),
            onClick: () => {
              void navigate(`/p/${slug}/pipeline`);
            },
          }}
        />
      ) : null}

      <DndContext onDragEnd={handleDragEnd}>
        <div
          role="grid"
          aria-label={t('calendar.grid')}
          onKeyDown={onGridKey}
          className="flex flex-col gap-1"
        >
          <div role="row" className="grid grid-cols-7 gap-1">
            {WEEKDAY_KEYS.map((name) => (
              <div key={name} role="columnheader" className="text-center text-sm text-muted">
                {t(`calendar.weekday.${name}`)}
              </div>
            ))}
          </div>
          {shownWeeks.map((week) => (
            <div key={week[0]} role="row" className="grid grid-cols-7 gap-1">
              {week.map((day) => (
                <DayCell
                  key={day}
                  day={day}
                  inMonth={day.slice(5, 7) === String(month).padStart(2, '0')}
                  isToday={day === todayKey}
                  selected={day === selectedDay}
                  items={itemsByDay.get(day) ?? []}
                  timeZone={timeZone}
                  onSelect={setSelectedDay}
                  onReschedule={setRescheduling}
                />
              ))}
            </div>
          ))}
        </div>
      </DndContext>

      {rescheduling ? (
        <form
          aria-label={t('calendar.rescheduleTitle')}
          onSubmit={(event) => {
            submitReschedule(event, rescheduling);
          }}
          className="flex flex-wrap items-end gap-2"
        >
          <label className="flex flex-col text-sm">
            {t('calendar.date')}
            <input name="date" type="date" required />
          </label>
          <label className="flex flex-col text-sm">
            {t('calendar.time')}
            <input name="time" type="time" required />
          </label>
          <button type="submit">{t('calendar.rescheduleConfirm')}</button>
          <button
            type="button"
            onClick={() => {
              setRescheduling(null);
            }}
          >
            {t('calendar.cancel')}
          </button>
        </form>
      ) : null}

      <ConfirmDialog
        open={pending !== null}
        title={t('calendar.confirm.title')}
        description={
          pending
            ? t('calendar.confirm.description')
                .replace('{from}', dayKey(pending.item.scheduled_at, timeZone))
                .replace('{to}', pending.targetLabel)
            : ''
        }
        confirmLabel={t('calendar.confirm.action')}
        onCancel={() => {
          setPending(null);
        }}
        onConfirm={() => {
          if (!pending) return;
          reschedule.mutate({
            params: {
              path: { project_id: projectId, publication_id: pending.item.publication_id },
            },
            body: { scheduled_at: pending.targetIso },
          });
        }}
      />
    </section>
  );
}

function formText(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === 'string' ? value : '';
}

function errorTitle(error: unknown): string {
  const title = (error as { title?: unknown } | null)?.title;
  return typeof title === 'string' ? title : t('calendar.reschedule.failed');
}
