// Aba SEO do Estúdio (F1-T26b): campos com contadores ao vivo, validados pelas regras do backend.
import { useEffect, useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const SEO_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/seo';
const SEO_VALIDATE_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/seo/validate';
const DEBOUNCE_MS = 300;

interface SeoTabProps {
  projectId: string;
  productionId: string;
}

interface SeoForm {
  title: string;
  description: string;
  tags: string;
  hashtags: string;
  category: string;
}

interface SeoCheck {
  problems: string[];
  title_chars: number;
  title_max: number;
  description_bytes: number;
  tags_chars: number;
  hashtags: number;
}

const EMPTY: SeoForm = { title: '', description: '', tags: '', hashtags: '', category: '' };
const PROBLEM_LABEL: Record<string, string> = {
  title_empty: 'studio.seo.problem.titleEmpty',
  title_too_long: 'studio.seo.problem.titleTooLong',
  title_forbidden_chars: 'studio.seo.problem.titleChars',
  description_too_long: 'studio.seo.problem.descriptionTooLong',
  tags_too_long: 'studio.seo.problem.tagsTooLong',
  too_many_hashtags: 'studio.seo.problem.hashtagsTooMany',
};

function listOf(value: string): string[] {
  return value
    .split(',')
    .map((item) => item.trim())
    .filter((item) => item !== '');
}

function toBody(form: SeoForm) {
  return {
    title: form.title,
    description: form.description,
    tags: listOf(form.tags),
    hashtags: listOf(form.hashtags),
    category: form.category,
  };
}

/** Metadados de SEO: contadores e erros vêm do endpoint de validação, sem regra duplicada na UI. */
export function SeoTab({ projectId, productionId }: SeoTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const current = api.useQuery('get', SEO_PATH, { params: { path } }, { enabled, retry: false });
  const validate = api.useMutation('post', SEO_VALIDATE_PATH);
  const save = api.useMutation('put', SEO_PATH);
  const [edited, setEdited] = useState<SeoForm | null>(null);
  const [check, setCheck] = useState<SeoCheck | null>(null);

  const base: SeoForm = current.data
    ? {
        title: current.data.title,
        description: current.data.description,
        tags: current.data.tags.join(', '),
        hashtags: current.data.hashtags.join(', '),
        category: current.data.category,
      }
    : EMPTY;
  const form = edited ?? base;
  const body = toBody(form);
  const key = JSON.stringify(body);
  const validateNow = validate.mutate;

  useEffect(() => {
    const timer = setTimeout(() => {
      validateNow(
        {
          params: { path: { project_id: projectId, production_id: productionId } },
          body: JSON.parse(key) as ReturnType<typeof toBody>,
        },
        {
          onSuccess: (result) => {
            setCheck(result);
          },
        },
      );
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [key, projectId, productionId, validateNow]);

  const update = (field: keyof SeoForm, value: string) => {
    setEdited({ ...form, [field]: value });
  };
  const problems = check?.problems ?? [];
  const blocked = problems.length > 0 || form.title.trim() === '';

  return (
    <form
      className="flex max-w-3xl flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (blocked) return;
        save.mutate({ params: { path }, body });
      }}
    >
      <label className="flex flex-col gap-1 text-sm text-muted">
        {t('studio.seo.title')}
        <input
          value={form.title}
          onChange={(event) => {
            update('title', event.target.value);
          }}
          aria-describedby="seo-title-count"
          className="rounded-md border border-border bg-bg p-2 text-text"
        />
        <span id="seo-title-count" className="text-xs">
          {check ? check.title_chars : form.title.length}/{check?.title_max ?? 100}
        </span>
      </label>
      <label className="flex flex-col gap-1 text-sm text-muted">
        {t('studio.seo.description')}
        <textarea
          value={form.description}
          rows={6}
          onChange={(event) => {
            update('description', event.target.value);
          }}
          className="rounded-md border border-border bg-bg p-2 text-text"
        />
        <span className="text-xs">{check?.description_bytes ?? 0}/5000 bytes</span>
      </label>
      <label className="flex flex-col gap-1 text-sm text-muted">
        {t('studio.seo.tags')}
        <input
          value={form.tags}
          onChange={(event) => {
            update('tags', event.target.value);
          }}
          className="rounded-md border border-border bg-bg p-2 text-text"
        />
        <span className="text-xs">{check?.tags_chars ?? 0}/500</span>
      </label>
      <label className="flex flex-col gap-1 text-sm text-muted">
        {t('studio.seo.hashtags')}
        <input
          value={form.hashtags}
          onChange={(event) => {
            update('hashtags', event.target.value);
          }}
          className="rounded-md border border-border bg-bg p-2 text-text"
        />
        <span className="text-xs">{check?.hashtags ?? 0}/3</span>
      </label>

      {problems.length > 0 ? (
        <ul role="alert" className="flex flex-col gap-1 text-sm text-danger-fg">
          {problems.map((problem) => (
            <li key={problem}>{t(PROBLEM_LABEL[problem] ?? 'studio.seo.problem.generic')}</li>
          ))}
        </ul>
      ) : null}

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={blocked || save.isPending}
          className="rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
        >
          {t('studio.seo.save')}
        </button>
        {save.isSuccess ? (
          <p role="status" className="text-sm text-muted">
            {t('studio.seo.saved')}
          </p>
        ) : null}
      </div>
    </form>
  );
}
