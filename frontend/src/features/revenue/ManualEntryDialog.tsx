// Formulário de lançamento manual de receita (F4-T12, passo 4): afiliado, patrocínio, produto
// digital ou associação. Valor em moeda estrangeira exige a taxa informada pelo usuário (USD = 1).
import { zodResolver } from '@hookform/resolvers/zod';
import { useEffect, useRef } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { z } from 'zod';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';
import { normalizeAmount, previewUsd } from '@/features/revenue/money';

const ENTRIES_PATH = '/api/v1/projects/{project_id}/revenue/entries';
const LINKS_PATH = '/api/v1/projects/{project_id}/monetization/links';
const STREAMS = ['affiliate', 'sponsorship', 'digital_product', 'memberships'] as const;
const CURRENCIES = ['BRL', 'USD', 'EUR'] as const;

const USD_FORMAT = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'USD' });

const schema = z
  .object({
    stream: z.enum(STREAMS),
    occurredOn: z.string().min(1, t('revenue.entry.dateRequired')),
    amount: z
      .string()
      .refine((value) => normalizeAmount(value) !== null && Number(normalizeAmount(value)) > 0, {
        message: t('revenue.entry.amountInvalid'),
      }),
    currency: z.enum(CURRENCIES),
    fxRate: z.string(),
    linkId: z.string(),
    note: z.string().max(500),
  })
  .superRefine((values, ctx) => {
    if (values.currency === 'USD') return;
    const rate = normalizeAmount(values.fxRate);
    if (rate === null || Number(rate) <= 0) {
      ctx.addIssue({ code: 'custom', path: ['fxRate'], message: t('revenue.entry.rateRequired') });
    }
  });

type FormValues = z.infer<typeof schema>;
type EntryIn = components['schemas']['EntryIn'];
type LinkOut = components['schemas']['LinkOut'];

/** Hoje no calendário local, em `AAAA-MM-DD` (a data limite real é checada no backend). */
function todayIso(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/**
 * Abre o `<dialog>` como modal nativo (foco preso, Esc fecha). Sem `showModal` (jsdom), liga só o
 * atributo `open`; o navegador real sempre usa a API nativa.
 */
function openDialog(dialog: HTMLDialogElement) {
  if (typeof dialog.showModal === 'function') dialog.showModal();
  else dialog.setAttribute('open', '');
}

function closeDialog(dialog: HTMLDialogElement) {
  if (typeof dialog.close === 'function') {
    if (dialog.open) dialog.close();
  } else {
    dialog.removeAttribute('open');
  }
}

export function ManualEntryDialog({
  projectId,
  onSaved,
  onCancel,
}: {
  projectId: string;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  // Guardado em ref: o pai passa uma função nova a cada render e não deve reabrir/devolver o foco.
  const onCancelRef = useRef(onCancel);
  useEffect(() => {
    onCancelRef.current = onCancel;
  });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    // O gatilho é o elemento focado no momento de abrir; ao fechar, o foco volta para ele.
    const opener = document.activeElement as HTMLElement | null;
    // Esc (ou o fechamento nativo) avisa o pai, que desmonta o diálogo.
    const handleClose = () => {
      onCancelRef.current();
    };
    dialog.addEventListener('close', handleClose);
    openDialog(dialog);
    return () => {
      // Remove o ouvinte antes de fechar, para o fechamento do desmonte não chamar onCancel de novo.
      dialog.removeEventListener('close', handleClose);
      closeDialog(dialog);
      opener?.focus();
    };
  }, []);

  const links = api.useQuery('get', LINKS_PATH, { params: { path: { project_id: projectId } } });
  const create = api.useMutation('post', ENTRIES_PATH);
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      stream: 'affiliate',
      occurredOn: todayIso(),
      amount: '',
      currency: 'BRL',
      fxRate: '',
      linkId: '',
      note: '',
    },
  });
  const currency = useWatch({ control: form.control, name: 'currency' });
  const amount = useWatch({ control: form.control, name: 'amount' });
  const fxRate = useWatch({ control: form.control, name: 'fxRate' });
  const needsRate = currency !== 'USD';

  const normalizedAmount = normalizeAmount(amount);
  const normalizedRate = normalizeAmount(fxRate);
  const usdPreview =
    needsRate && normalizedAmount !== null && normalizedRate !== null
      ? previewUsd(normalizedAmount, normalizedRate)
      : null;
  const serverProblem = create.error as { title?: string; detail?: string } | null;
  const linkList: LinkOut[] = links.data ?? [];

  async function onSubmit(values: FormValues) {
    const body: EntryIn = {
      stream: values.stream,
      occurred_on: values.occurredOn,
      amount: normalizeAmount(values.amount) ?? values.amount,
      currency: values.currency,
      fx_rate: values.currency === 'USD' ? null : (normalizeAmount(values.fxRate) ?? null),
      monetization_link_id: values.linkId || null,
      publication_id: null,
      note: values.note,
    };
    try {
      await create.mutateAsync({ params: { path: { project_id: projectId } }, body });
    } catch {
      return; // o erro do servidor aparece no formulário (create.isError)
    }
    form.reset();
    onSaved();
  }

  const disabled = form.formState.isSubmitting || (needsRate && normalizedRate === null);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="revenue-entry-title"
      className="m-auto flex max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] flex-col gap-3 overflow-y-auto rounded-[var(--radius-card)] border border-border bg-surface p-4 text-text backdrop:bg-scrim"
    >
      <h2 id="revenue-entry-title" className="text-base font-semibold text-text">
        {t('revenue.entry.title')}
      </h2>
      <form
        onSubmit={(event) => void form.handleSubmit(onSubmit)(event)}
        className="grid gap-3 sm:grid-cols-2"
        noValidate
      >
        <label className="flex flex-col gap-1 text-sm text-text">
          {t('revenue.entry.stream')}
          <select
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
            max={todayIso()}
            aria-invalid={form.formState.errors.occurredOn !== undefined}
            aria-describedby={form.formState.errors.occurredOn ? 'revenue-date-error' : undefined}
            className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            {...form.register('occurredOn')}
          />
        </label>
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
                  ? 'revenue-rate-hint revenue-rate-error'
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
              {`≈ ${USD_FORMAT.format(Number(usdPreview))}`}
            </p>
          )}
          {form.formState.errors.amount && (
            <p id="revenue-amount-error" role="alert" className="text-sm text-danger-fg">
              {form.formState.errors.amount.message}
            </p>
          )}
          {form.formState.errors.fxRate && (
            <p id="revenue-rate-error" role="alert" className="text-sm text-danger-fg">
              {form.formState.errors.fxRate.message}
            </p>
          )}
          {form.formState.errors.occurredOn && (
            <p id="revenue-date-error" role="alert" className="text-sm text-danger-fg">
              {form.formState.errors.occurredOn.message}
            </p>
          )}
          {create.isError && (
            <p role="alert" className="text-sm text-danger-fg">
              {serverProblem?.detail ?? serverProblem?.title ?? t('problem.generic')}
            </p>
          )}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={disabled}
              className="rounded-[var(--radius-control)] bg-accent px-3 py-2 text-sm font-medium text-accent-fg disabled:opacity-50"
            >
              {t('revenue.entry.save')}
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
