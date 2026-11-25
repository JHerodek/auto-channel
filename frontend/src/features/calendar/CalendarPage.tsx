import { DndContext, useDraggable, useDroppable } from '@dnd-kit/core';
import type { DragEndEvent } from '@dnd-kit/core';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { zonedToUtc } from '@/lib/zoned';

import {
  dayKey,
  inWindow,
  monthGrid,
  monthRange,
  rescheduleTo,
  timeLabel,
  yearMonthOf,
} from './calendarMath';
import type { TimeWindow } from './calendarMath';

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

type View = 'month' | 'week' | 'list';
const VIEWS: readonly View[] = ['month', 'week', 'list'];

// A semana começa na segunda-feira (a grade em `monthGrid` segue a mesma ordem).
const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;

/** Tradução se a chave existe; senão o valor bruto (plataforma nova não mostra a chave crua). */
function platformLabel(platform: string): string {
  const key = `distribution.platform.${platform}`;
  const text = t(key);
  return text === key ? platform : text;
}

/** Dia `AAAA-MM-DD` por extenso, para leitores de tela (a data não depende do fuso do navegador). */
function fullDayLabel(day: string): string {
  return new Intl.DateTimeFormat('pt-BR', { dateStyle: 'full', timeZone: 'UTC' }).format(
    new Date(`${day}T00:00:00Z`),
  );
}

/** Chip de uma publicação: arrastável, com estado, plataforma e janela ideal em texto. */
function Chip({
  item,
  timeZone,
  windows,
  onReschedule,
}: {
  item: CalendarItem;
  timeZone: string;
  windows: TimeWindow[];
  onReschedule: (item: CalendarItem) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: item.publication_id,
    data: { item },
  });
  const time = timeLabel(item.scheduled_at, timeZone);
  const ideal = inWindow(time, windows);
  return (
    <div
      ref={setNodeRef}
      style={{
        transform: transform
          ? `translate(${String(transform.x)}px, ${String(transform.y)}px)`
          : undefined,
        opacity: isDragging ? 0.6 : 1,
      }}
      className={`flex items-center gap-1 rounded-md border bg-surface-2 px-1 py-0.5 text-xs ${
        ideal ? 'border-accent' : 'border-border'
      }`}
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
        {time} {item.title}
      </span>
      {ideal ? (
        <span className="shrink-0 text-text">
          <span aria-hidden="true">★ </span>
          {t('calendar.idealWindow')}
        </span>
      ) : null}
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

/**
 * Célula de um dia (`gridcell`): alvo de soltura e ela mesma recebe o foco (tabindex móvel),
 * por isso `aria-selected` fica no elemento focado. Setas navegam; Enter ou Espaço seleciona.
 */
function DayCell({
  day,
  inMonth,
  isToday,
  selected,
  focusable,
  items,
  timeZone,
  windows,
  onSelect,
  onFocusDay,
  onReschedule,
}: {
  day: string;
  inMonth: boolean;
  isToday: boolean;
  selected: boolean;
  focusable: boolean;
  items: CalendarItem[];
  timeZone: string;
  windows: TimeWindow[];
  onSelect: (day: string) => void;
  onFocusDay: (day: string) => void;
  onReschedule: (item: CalendarItem) => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: day });
  const dayNumber = Number(day.slice(8, 10));
  return (
    <div
      ref={setNodeRef}
      role="gridcell"
      data-day={day}
      tabIndex={focusable ? 0 : -1}
      aria-selected={selected}
      aria-current={isToday ? 'date' : undefined}
      aria-label={`${fullDayLabel(day)}, ${String(items.length)} ${t('calendar.items')}`}
      onFocus={() => {
        onFocusDay(day);
      }}
      onClick={() => {
        onSelect(day);
      }}
      className={[
        'flex min-h-24 flex-col gap-1 rounded-md border p-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1',
        isOver || selected ? 'border-accent' : 'border-border',
        inMonth ? 'bg-surface' : 'bg-bg text-muted',
      ].join(' ')}
    >
      <span className={isToday ? 'w-fit px-1 font-semibold underline' : 'w-fit px-1'}>
        {dayNumber}
      </span>
      {items.map((item) => (
        <Chip
          key={item.publication_id}
          item={item}
          timeZone={timeZone}
          windows={windows}
          onReschedule={onReschedule}
        />
      ))}
    </div>
  );
}

/** Vista Lista: as publicações do mês em ordem cronológica, sem grade. */
function ListView({
  items,
  timeZone,
  windows,
  onReschedule,
}: {
  items: CalendarItem[];
  timeZone: string;
  windows: TimeWindow[];
  onReschedule: (item: CalendarItem) => void;
}) {
  if (items.length === 0) return <p className="text-sm text-muted">{t('calendar.list.empty')}</p>;
  return (
    <ol aria-label={t('calendar.list.label')} className="flex flex-col gap-2">
      {items.map((item) => {
        const time = timeLabel(item.scheduled_at, timeZone);
        const day = dayKey(item.scheduled_at, timeZone);
        return (
          <li
            key={item.publication_id}
            className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-surface p-3 text-sm"
          >
            <time dateTime={item.scheduled_at} className="w-40 shrink-0">
              {day.slice(8, 10)}/{day.slice(5, 7)} {time}
            </time>
            <span className="min-w-0 flex-1">{item.title}</span>
            <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted">
              {platformLabel(item.platform)}
            </span>
            <span className="text-xs text-muted">{t(`calendar.status.${item.status}`)}</span>
            {inWindow(time, windows) ? (
              <span className="text-xs text-text">
                <span aria-hidden="true">★ </span>
                {t('calendar.idealWindow')}
              </span>
            ) : null}
            <Button
              aria-label={t('calendar.rescheduleItem').replace('{title}', item.title)}
              onClick={() => {
                onReschedule(item);
              }}
            >
              {t('calendar.reschedule')}
            </Button>
          </li>
        );
      })}
    </ol>
  );
}

/** Calendário editorial (rota /p/:slug/calendar): Mês, Semana e Lista; arrastar e reagendar por teclado. */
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
  const [focusedDay, setFocusedDay] = useState<string | null>(null);
  const [view, setView] = useState<View>('month');
  // Plataformas desmarcadas; o padrão é mostrar todas (inclusive as que aparecerem depois).
  const [hiddenPlatforms, setHiddenPlatforms] = useState<ReadonlySet<string>>(new Set());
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

  const allItems = useMemo(() => (calendar.data?.items ?? []) as CalendarItem[], [calendar.data]);
  const platforms = useMemo(
    () => Array.from(new Set(allItems.map((item) => item.platform))).sort(),
    [allItems],
  );
  const visibleItems = useMemo(
    () => allItems.filter((item) => !hiddenPlatforms.has(item.platform)),
    [allItems, hiddenPlatforms],
  );
  const itemsByDay = useMemo(() => {
    const map = new Map<string, CalendarItem[]>();
    for (const item of visibleItems) {
      const key = dayKey(item.scheduled_at, timeZone);
      map.set(key, [...(map.get(key) ?? []), item]);
    }
    return map;
  }, [visibleItems, timeZone]);
  const sortedItems = useMemo(
    () => [...visibleItems].sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at)),
    [visibleItems],
  );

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
  const shownDays = shownWeeks.flat();
  const windows: TimeWindow[] = (calendar.data?.suggested_windows ?? []).flatMap((slot) =>
    slot.start && slot.end ? [{ start: slot.start, end: slot.end }] : [],
  );
  // Tabindex móvel: só uma célula entra na ordem de tabulação (a focada, a selecionada ou a de hoje).
  const tabDay =
    [focusedDay, selectedDay, todayKey].find((day) => day && shownDays.includes(day)) ??
    shownDays.find((day) => day.slice(5, 7) === String(month).padStart(2, '0')) ??
    shownDays[0];

  function shiftMonth(delta: number) {
    const next = new Date(Date.UTC(year, month - 1 + delta, 1));
    setShownMonth({ year: next.getUTCFullYear(), month: next.getUTCMonth() + 1 });
  }

  function togglePlatform(platform: string, visible: boolean) {
    setHiddenPlatforms((current) => {
      const next = new Set(current);
      if (visible) next.delete(platform);
      else next.add(platform);
      return next;
    });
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

  // Navegação da grade: o foco fica na própria célula (padrão ARIA de grade).
  function onGridKey(event: KeyboardEvent<HTMLDivElement>) {
    const cell = event.target as HTMLElement;
    if (cell.getAttribute('role') !== 'gridcell') return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      setSelectedDay(cell.dataset.day ?? null);
      return;
    }
    const steps: Record<string, number> = {
      ArrowRight: 1,
      ArrowLeft: -1,
      ArrowDown: 7,
      ArrowUp: -7,
    };
    const cells = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>('[role="gridcell"]'),
    );
    const index = cells.indexOf(cell);
    if (index === -1) return;
    let target: number | undefined;
    const step = steps[event.key];
    if (step !== undefined) target = index + step;
    else if (event.key === 'Home') target = index - (index % 7);
    else if (event.key === 'End') target = index - (index % 7) + 6;
    if (target === undefined) return;
    event.preventDefault();
    cells[Math.min(Math.max(target, 0), cells.length - 1)]?.focus();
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
            {VIEWS.map((name) => (
              <Button
                key={name}
                variant={view === name ? 'primary' : 'secondary'}
                aria-pressed={view === name}
                onClick={() => {
                  setView(name);
                }}
              >
                {t(`calendar.view.${name}`)}
              </Button>
            ))}
          </div>
          <Button
            onClick={() => {
              shiftMonth(-1);
            }}
          >
            {t('calendar.prev')}
          </Button>
          <span aria-live="polite" className="min-w-40 text-center">
            {new Intl.DateTimeFormat('pt-BR', {
              month: 'long',
              year: 'numeric',
              timeZone: 'UTC',
            }).format(new Date(Date.UTC(year, month - 1, 1)))}
          </span>
          <Button
            onClick={() => {
              shiftMonth(1);
            }}
          >
            {t('calendar.next')}
          </Button>
        </div>
      </header>

      {platforms.length > 0 ? (
        <fieldset className="flex flex-wrap items-center gap-3 text-sm">
          <legend className="sr-only">{t('calendar.platforms')}</legend>
          <span aria-hidden="true" className="text-muted">
            {t('calendar.platforms')}:
          </span>
          {platforms.map((platform) => (
            <label key={platform} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={!hiddenPlatforms.has(platform)}
                onChange={(event) => {
                  togglePlatform(platform, event.target.checked);
                }}
              />
              {platformLabel(platform)}
            </label>
          ))}
        </fieldset>
      ) : null}

      {failure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {failure}
        </p>
      ) : null}

      {windows.length > 0 ? (
        <div className="flex flex-wrap gap-2 text-sm" aria-label={t('calendar.windows')}>
          {windows.map((slot) => (
            <span
              key={`${slot.start}-${slot.end}`}
              className="rounded-md bg-surface-2 px-2 py-1 text-text"
            >
              <span aria-hidden="true">★ </span>
              {t('calendar.window').replace('{start}', slot.start).replace('{end}', slot.end)}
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
        {view === 'list' ? (
          <ListView
            items={sortedItems}
            timeZone={timeZone}
            windows={windows}
            onReschedule={setRescheduling}
          />
        ) : (
          <div
            role="grid"
            aria-label={t('calendar.grid')}
            onKeyDown={onGridKey}
            className="flex flex-col gap-1"
          >
            <div role="row" className="grid grid-cols-7 gap-1">
              {WEEKDAY_KEYS.map((name) => (
                <div key={name} role="columnheader" className="text-center text-sm text-muted">
                  <abbr title={t(`calendar.weekdayFull.${name}`)} className="no-underline">
                    {t(`calendar.weekday.${name}`)}
                  </abbr>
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
                    focusable={day === tabDay}
                    items={itemsByDay.get(day) ?? []}
                    timeZone={timeZone}
                    windows={windows}
                    onSelect={setSelectedDay}
                    onFocusDay={setFocusedDay}
                    onReschedule={setRescheduling}
                  />
                ))}
              </div>
            ))}
          </div>
        )}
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
          <Button type="submit" variant="primary">
            {t('calendar.rescheduleConfirm')}
          </Button>
          <Button
            onClick={() => {
              setRescheduling(null);
            }}
          >
            {t('calendar.cancel')}
          </Button>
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
