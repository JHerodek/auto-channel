import { Link } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import type { Components } from 'react-markdown';
import rehypeSanitize from 'rehype-sanitize';
import remarkGfm from 'remark-gfm';

import type { Chapter } from './useManual';

const COMPONENTS: Components = {
  // Links entre capítulos navegam dentro do app; os externos abrem fora, sem herdar a janela.
  a({ href, children }) {
    if (href?.startsWith('/')) return <Link to={href}>{children}</Link>;
    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  },
  // O manual funciona offline e não faz requisições: imagens remotas não são carregadas.
  img({ src, alt }) {
    if (!src || /^(https?:)?\/\//i.test(src)) return null;
    return <img src={src} alt={alt ?? ''} />;
  },
};

/** Renderiza o Markdown do capítulo sem HTML bruto: sem `dangerouslySetInnerHTML`, sanitizado. */
export function ChapterView({ chapter }: { chapter: Chapter }) {
  return (
    <article className="max-w-2xl space-y-3 text-sm leading-relaxed [&_a]:text-accent-fg [&_a]:underline">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeSanitize]}
        components={COMPONENTS}
      >
        {chapter.markdown}
      </ReactMarkdown>
    </article>
  );
}
