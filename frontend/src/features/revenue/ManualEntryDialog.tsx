// Formulário de lançamento manual de receita (F4-T12, passo 4): afiliado, patrocínio, produto
// digital ou associação. Valor em moeda estrangeira exige a taxa informada pelo usuário (USD = 1).
import { zodResolver } from '@hookform/resolvers/zod';
import { useEffect, useMemo, useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { z } from 'zod';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { QueryError } from '@/components/QueryError';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { useModalDialog } from '@/lib/useModalDialog';
import {
  formatUsd,
  normalizeAmount,
  parseAmount,
  previewUsd,
  rateToInput,
  sumDecimals,
} from '@/features/revenue/money';
import { todayIn } from '@/features/revenue/periods';

const ENTRIES_PATH = '/api/v1/projects/{project_id}/revenue/entries';
const ENTRY_PATH = '/api/v1/projects/{project_id}/revenue/entries/{entry_id}';
const LINKS_PATH = '/api/v1/projects/{project_id}/monetization/links';
const PUBLICATIONS_PATH = '/api/v1/projects/{project_id}/publications';
const STREAMS = ['affiliate', 'sponsorship', 'digital_product', 'memberships', 'other'] as const;
const CURRENCIES = ['BRL', 'USD', 'EUR'] as const;

const READ_AS = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

/** Mensagem de erro de um número digitado (valor ou taxa); `null` se for um decimal positivo. */
function numberProblem(raw: string, invalid: string, decimals: string): string | null {
  const parsed = parseAmount(raw);
  if ('problem' in parsed) return parsed.problem === 'decimals' ? decimals : invalid;
  return Number(parsed.value) > 0 ? null : invalid;
}

/** `today` é a data de hoje no fuso do projeto (AAAA-MM-DD); datas depois dela são recusadas. */
function buildSchema(today: string) {
  return z
    .object({
      stream: z.enum(STREAMS),
      occurredOn: z
        .string()
        .min(1, t('revenue.entry.dateRequired'))
        .refine((value) => value <= today, { message: t('revenue.entry.dateFuture') }),
      amount: z.string().superRefine((value, ctx) => {
        const message = numberProblem(
          value,
          t('revenue.entry.amountInvalid'),
          t('revenue.entry.amountDecimals'),
        );
        if (message !== null) ctx.addIssue({ code: 'custom', message });
      }),
      currency: z.enum(CURRENCIES),
      fxRate: z.string(),
      linkId: z.string(),
      publicationId: z.string(),
      note: z.string().max(500),
    })
    .superRefine((values, ctx) => {
      if (values.currency === 'USD') return;
      const message = numberProblem(
        values.fxRate,
        t('revenue.entry.rateRequired'),
        t('revenue.entry.rateDecimals'),
      );
      if (message !== null) ctx.addIssue({ code: 'custom', path: ['fxRate'], message });
    });
}

type FormValues = z.infer<ReturnType<typeof buildSchema>>;
type FieldName = keyof FormValues;

/** Campo do formulário para cada campo/código que o servidor pode apontar (problem+json). */
const SERVER_FIELDS: Record<string, FieldName> = {
  stream: 'stream',
  occurred_on: 'occurredOn',
  amount: 'amount',
  currency: 'currency',
  fx_rate: 'fxRate',
  monetization_link_id: 'linkId',
  publication_id: 'publicationId',
  note: 'note',
};
const SERVER_CODES: Record<string, FieldName> = {
  'revenue.date_in_future': 'occurredOn',
  'revenue.publication_not_found': 'publicationId',
  'revenue.link_not_found': 'linkId',
};

interface Problem {
  title?: string;
  detail?: string;
  code?: string;
  errors?: { field?: string; message?: string }[];
}
type EntryIn = components['schemas']['EntryIn'];
type EntryOut = components['schemas']['EntryOut'];
type EntryPatch = components['schemas']['EntryPatch'];
type LinkOut = components['schemas']['LinkOut'];

/** Valores iniciais do formulário a partir de um lançamento existente (modo edição). */
function valuesFromEntry(entry: EntryOut): FormValues {
  const currency = (CURRENCIES as readonly string[]).includes(entry.currency)
    ? (entry.currency as FormValues['currency'])
    : 'BRL';
  const stream = (STREAMS as readonly string[]).includes(entry.stream)
    ? (entry.stream as FormValues['stream'])
    : 'affiliate';
  return {
    stream,
    occurredOn: entry.occurred_on,
    amount: rateToInput(entry.amount),
    currency,
    fxRate: currency === 'USD' || entry.fx_rate === null ? '' : rateToInput(entry.fx_rate),
    linkId: entry.monetization_link_id ?? '',
    publicationId: entry.publication_id ?? '',
    note: entry.note,
  };
}

function toBody(values: FormValues): EntryIn {
  return {
    stream: values.stream,
    occurred_on: values.occurredOn,
    amount: normalizeAmount(values.amount) ?? values.amount,
    currency: values.currency,
    fx_rate: values.currency === 'USD' ? null : (normalizeAmount(values.fxRate) ?? null),
    monetization_link_id: values.linkId || null,
    publication_id: values.publicationId || null,
    note: values.note,
  };
}

/** Compara dois decimais pelo valor (`250` = `250.0000`), sem `float`. */
function sameDecimal(a: string | number | null | undefined, b: string | number | null | undefined) {
  if (a == null || b == null) return a == b;
  const left = normalizeAmount(String(a));
  const right = normalizeAmount(String(b));
  if (left === null || right === null) return a === b;
  return sumDecimals([left]) === sumDecimals([right]);
}

/** Só os campos que mudaram em relação ao lançamento original (corpo do PATCH). */
function changedFields(original: EntryIn, next: EntryIn): EntryPatch {
  const patch: EntryPatch = {};
  if (original.stream !== next.stream) patch.stream = next.stream;
  if (original.occurred_on !== next.occurred_on) patch.occurred_on = next.occurred_on;
  if (!sameDecimal(original.amount, next.amount)) patch.amount = next.amount;
  if (original.currency !== next.currency) patch.currency = next.currency;
  if (!sameDecimal(original.fx_rate, next.fx_rate)) patch.fx_rate = next.fx_rate ?? null;
  if ((original.monetization_link_id ?? null) !== (next.monetization_link_id ?? null)) {
    patch.monetization_link_id = next.monetization_link_id ?? null;
  }
  if ((original.publication_id ?? null) !== (next.publication_id ?? null)) {
    patch.publication_id = next.publication_id ?? null;
  }
  if (original.note !== next.note) patch.note = next.note;
  return patch;
}

export function ManualEntryDialog({
  projectId,
  entry,
  timezone = Intl.DateTimeFormat().resolvedOptions().timeZone,
  displayCurrency = 'USD',
  defaultFxRate,
  onSaved,
  onCancel,
}: {
  projectId: string;
  /** Lançamento a editar; sem ele, o diálogo cria um novo. */
  entry?: EntryOut | undefined;
  /** Fuso do projeto: define o "hoje" que limita a data do lançamento. */
  timezone?: string;
  /** Moeda de exibição e taxa padrão (Configurações). A taxa pré-preenche o campo, editável. */
  displayCurrency?: string | undefined;
  defaultFxRate?: string | null | undefined;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const dialogRef = useModalDialog(onCancel);

  const toast = useToast();
  const today = todayIn(timezone);
  const schema = useMemo(() => buildSchema(today), [today]);
  const create = api.useMutation('post', ENTRIES_PATH);
  const update = api.useMutation('patch', ENTRY_PATH);
  const editing = entry !== undefined;
  const initialValues = useMemo<FormValues>(
    () =>
      entry
        ? valuesFromEntry(entry)
        : {
            stream: 'affiliate',
            occurredOn: today,
            amount: '',
            currency: 'BRL',
            fxRate: '',
            linkId: '',
            publicationId: '',
            note: '',
          },
    // O lançamento em edição não muda enquanto o diálogo está aberto.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: initialValues,
  });
  const stream = useWatch({ control: form.control, name: 'stream' });
  const isAffiliate = stream === 'affiliate';
  // Links de afiliado só fazem sentido no tipo Afiliado (o schema do link não traz o tipo).
  const links = api.useQuery(
    'get',
    LINKS_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: isAffiliate },
  );
  const publications = api.useQuery('get', PUBLICATIONS_PATH, {
    params: { path: { project_id: projectId }, query: { limit: 200 } },
  });
  useEffect(() => {
    if (!isAffiliate) form.setValue('linkId', '');
  }, [isAffiliate, form]);
  const currency = useWatch({ control: form.control, name: 'currency' });
  const amount = useWatch({ control: form.control, name: 'amount' });
  const fxRate = useWatch({ control: form.control, name: 'fxRate' });
  const needsRate = currency !== 'USD';
  // A taxa padrão vale para a moeda de exibição (ex.: BRL); outra moeda (EUR) fica em branco, para
  // não usar uma taxa de outra moeda. Só preenche enquanto o usuário não editou o campo.
  const prefillRate =
    defaultFxRate != null && currency === displayCurrency ? rateToInput(defaultFxRate) : '';
  const { dirtyFields } = form.formState;
  const rateDirty = dirtyFields.fxRate === true;
  useEffect(() => {
    if (!rateDirty && !editing) form.setValue('fxRate', prefillRate);
  }, [prefillRate, rateDirty, editing, form]);

  const normalizedAmount = normalizeAmount(amount);
  const normalizedRate = normalizeAmount(fxRate);
  const usdPreview =
    needsRate && normalizedAmount !== null && normalizedRate !== null
      ? previewUsd(normalizedAmount, normalizedRate)
      : null;
  const linkList: LinkOut[] = links.data ?? [];
  const publicationList = publications.data?.items ?? [];
  const interpretedAmount = normalizeAmount(amount);
  const saving = form.formState.isSubmitting;
  const { errors } = form.formState;
  // Erro do servidor que não aponta para um campo continua no bloco geral.
  const [unmappedProblem, setUnmappedProblem] = useState<Problem | null>(null);

  /** Distribui o problem+json pelos campos; devolve `false` se nenhum campo foi apontado. */
  function applyServerErrors(problem: Problem): boolean {
    const mapped: FieldName[] = [];
    const target = (field: FieldName | undefined, message: string) => {
      if (field === undefined) return;
      form.setError(field, { type: 'server', message });
      mapped.push(field);
    };
    for (const item of problem.errors ?? []) {
      const last = (item.field ?? '').split('.').pop() ?? '';
      target(SERVER_FIELDS[last], item.message ?? problem.title ?? t('problem.generic'));
    }
    if (mapped.length === 0 && problem.code !== undefined) {
      target(SERVER_CODES[problem.code], problem.title ?? problem.detail ?? t('problem.generic'));
    }
    return mapped.length > 0;
  }

  async function onSubmit(values: FormValues) {
    const body = toBody(values);
    setUnmappedProblem(null);
    try {
      if (entry) {
        const patch = changedFields(toBody(initialValues), body);
        // Nada mudou: não há o que enviar.
        if (Object.keys(patch).length === 0) {
          onCancel();
          return;
        }
        await update.mutateAsync({
          params: { path: { project_id: projectId, entry_id: entry.id } },
          body: patch,
        });
      } else {
        await create.mutateAsync({ params: { path: { project_id: projectId } }, body });
      }
    } catch (error) {
      const problem = error as Problem;
      if (!applyServerErrors(problem)) setUnmappedProblem(problem);
      return;
    }
    form.reset();
    toast.show(t('revenue.entry.saved'), 'success');
    onSaved();
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="revenue-entry-title"
      className="m-auto flex max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] flex-col gap-3 overflow-y-auto rounded-[var(--radius-card)] border border-border bg-surface p-4 text-text backdrop:bg-scrim"
    >
      <h2 id="revenue-entry-title" className="text-base font-semibold text-text">
        {editing ? t('revenue.entry.editTitle') : t('revenue.entry.title')}
      </h2>
      <form
        onSubmit={(event) => void form.handleSubmit(onSubmit)(event)}
        className="grid gap-3 sm:grid-cols-2"
        noValidate
      >
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('revenue.entry.stream')}
          <select
            aria-invalid={errors.stream !== undefined}
            className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('stream')}
          >
            {STREAMS.map((stream) => (
              <option key={stream} value={stream}>
                {t(`revenue.entry.stream.${stream}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('revenue.entry.date')}
          <input
            type="date"
            max={today}
            aria-invalid={form.formState.errors.occurredOn !== undefined}
            aria-describedby={
              form.formState.errors.occurredOn ? 'revenue-occurredOn-error' : undefined
            }
            className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('occurredOn')}
          />
        </label>
        <div className="flex flex-col gap-1">
          <label className="flex flex-col gap-1 text-sm text-text">
            {t('revenue.entry.amount')}
            <input
              inputMode="decimal"
              placeholder="250,00"
              aria-invalid={form.formState.errors.amount !== undefined}
              aria-describedby={form.formState.errors.amount ? 'revenue-amount-error' : undefined}
              className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
              {...form.register('amount')}
            />
          </label>
          {interpretedAmount !== null && Number(interpretedAmount) > 0 && (
            <span className="text-xs text-muted" aria-live="polite">
              {t('revenue.entry.readAs').replace(
                '{value}',
                READ_AS.format(Number(interpretedAmount)),
              )}
            </span>
          )}
        </div>
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('revenue.entry.currency')}
          <select
            className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('currency')}
          >
            {CURRENCIES.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </label>
        {needsRate && (
          <label className="flex flex-col gap-1 text-sm text-text">
            {t('revenue.entry.rate')}
            <input
              inputMode="decimal"
              aria-invalid={form.formState.errors.fxRate !== undefined}
              aria-describedby={
                form.formState.errors.fxRate
                  ? 'revenue-rate-hint revenue-fxRate-error'
                  : 'revenue-rate-hint'
              }
              className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
              {...form.register('fxRate')}
            />
            <span id="revenue-rate-hint" className="text-xs text-muted">
              {t('revenue.entry.rateHint')}
            </span>
          </label>
        )}
        {isAffiliate ? (
          links.isError ? (
            <QueryError
              message={t('revenue.entry.linkError')}
              onRetry={() => {
                void links.refetch();
              }}
            />
          ) : (
            <label className="flex flex-col gap-1 text-sm text-text">
              {t('revenue.entry.link')}
              <select
                className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
                {...form.register('linkId')}
              >
                <option value="">{t('revenue.entry.noLink')}</option>
                {linkList.map((link) => (
                  <option key={link.id} value={link.id}>
                    {link.name}
                  </option>
                ))}
              </select>
            </label>
          )
        ) : (
          <p className="self-end text-xs text-muted">{t('revenue.entry.linkOnlyAffiliate')}</p>
        )}
        {publications.isError ? (
          <QueryError
            message={t('revenue.entry.publicationError')}
            onRetry={() => {
              void publications.refetch();
            }}
          />
        ) : (
          <label className="flex flex-col gap-1 text-sm text-text">
            {t('revenue.entry.publication')}
            <select
              className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
              {...form.register('publicationId')}
            >
              <option value="">{t('revenue.entry.noPublication')}</option>
              {publicationList.map((item) => (
                <option key={item.id} value={item.id}>
                  {`${item.title} (${item.platform})`}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex flex-col gap-1 text-sm text-text sm:col-span-2">
          {t('revenue.entry.note')}
          <input
            className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('note')}
          />
        </label>

        <div className="flex flex-col gap-2 sm:col-span-2">
          {usdPreview !== null && (
            <p className="text-sm tabular-nums text-muted" aria-live="polite">
              {`≈ ${formatUsd(usdPreview)}`}
            </p>
          )}
          {(['amount', 'fxRate', 'occurredOn', 'linkId', 'publicationId', 'stream'] as const).map(
            (field) =>
              errors[field] && (
                <p
                  key={field}
                  id={`revenue-${field}-error`}
                  role="alert"
                  className="text-sm text-danger-fg"
                >
                  {errors[field].message}
                </p>
              ),
          )}
          {unmappedProblem !== null && (
            <p role="alert" className="text-sm text-danger-fg">
              {unmappedProblem.detail ?? unmappedProblem.title ?? t('problem.generic')}
            </p>
          )}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={saving}
              aria-busy={saving}
              className="rounded-[var(--radius-control)] bg-accent px-3 py-2 text-sm font-medium text-on-accent disabled:opacity-50"
            >
              {saving ? t('revenue.entry.saving') : t('revenue.entry.save')}
            </button>
            <button
              type="button"
              onClick={onCancel}
              className="rounded-[var(--radius-control)] border border-border px-3 py-2 text-sm text-text"
            >
              {t('revenue.entry.cancel')}
            </button>
          </div>
        </div>
      </form>
    </dialog>
  );
}
