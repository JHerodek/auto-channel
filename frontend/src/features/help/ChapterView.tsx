import ReactMarkdown from 'react-markdown';
import rehypeSanitize from 'rehype-sanitize';
import remarkGfm from 'remark-gfm';

import type { Chapter } from './useManual';

/** Renderiza o Markdown do capítulo sem HTML bruto: sem `dangerouslySetInnerHTML`, sanitizado. */
export function ChapterView({ chapter }: { chapter: Chapter }) {
  return (
    <article className="prose max-w-2xl space-y-3 text-sm leading-relaxed">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
        {chapter.markdown}
      </ReactMarkdown>
    </article>
  );
}
