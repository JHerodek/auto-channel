# Frontend: stack, estrutura e design visual

> Status: proposta v0.1. Complementa `docs/UI-UX.md` (telas e fluxos) e `docs/ARQUITETURA.md` (stack). Este documento define **como** a interface é construída e **qual é a aparência** dela.

## 1. Referência visual

O estilo segue o modelo de *dashboard admin responsivo com modo claro/escuro* ([referência](https://share.google/w8s6m2i77KTE6dOH4)): sidebar de ícones à esquerda, cartões arredondados com anel de progresso, tabela de pedidos recentes, coluna lateral de atualizações e analytics, e layout mobile em coluna única.

| Elemento do modelo | Uso no Auto-Channel |
|---|---|
| Sidebar vertical com ícone + rótulo, item ativo destacado | Navegação do shell (UI-UX §3) |
| Cartões de métrica com anel de progresso | Visão Geral e Painel: custos do mês, cotas, aprovações pendentes |
| Tabela "Recent Orders" com status colorido | Fila (`/queue`), Ideias, Publicações |
| Coluna "Recent Updates" | Atividade recente: jobs concluídos, falhas, publicações |
| Cartões "Analytics" com delta (+/−) | Analytics e Receita |
| Alternador de tema no topo | `☀/☾` (Claro, Escuro, Sistema) |
| Layout mobile com menu recolhido | Barra inferior com 5 itens (UI-UX §3) |

Cor de destaque: o modelo usa um índigo. No Auto-Channel o `--accent` **muda por projeto** (vem do brand kit), com o índigo como padrão. Isso mantém o princípio "contexto sempre visível" (UI-UX §1).

## 2. Stack

| Camada | Escolha |
|---|---|
| Build | Vite, TypeScript `strict` |
| UI | React 18, Tailwind, shadcn/ui (Radix) |
| Dados do servidor | TanStack Query, cliente gerado do OpenAPI |
| Tempo real | SSE (`EventSource`) alimentando o cache do TanStack Query |
| Rotas | React Router (sitemap em UI-UX §2) |
| Arrastar e soltar | dnd-kit, com sensores de teclado |
| Ícones | lucide-react |
| Gráficos | Recharts, com as cores de `--chart-*` |
| Testes | Vitest + Testing Library; Playwright para E2E |

Dependência nova exige justificativa no PR (tamanho, licença, manutenção).

## 3. Estrutura de pastas

```
frontend/src/
├── app/           Shell (layout, sidebar, topbar), providers, rotas, tema
├── components/    Componentes compartilhados (ui/ = shadcn; os demais são do projeto)
├── features/      Uma pasta por área: pipeline, ideas, productions, settings, publishing (contas conectadas), queue, help, auth, onboarding…
│   └── <feature>/ api/ (hooks do TanStack Query) · components/ · routes.tsx · __tests__/
├── api/           `client.ts` (openapi-fetch + openapi-react-query) e `schema.d.ts` gerado por `pnpm gen:api` (não editar)
├── lib/           Formatadores (datas, moeda, duração), `t()` de textos, utilitários
├── locales/       Catálogo de textos (`pt-BR.json`)
├── hooks/         Hooks genéricos (atalhos, SSE, media query)
└── styles/        tokens.css, globals.css
```

- Uma *feature* não importa de outra *feature*; o que for comum sobe para `components/` ou `lib/`.
- Componentes de tela ficam finos: lógica de dados em hooks da própria *feature*.

## 4. Tokens de design

Todas as cores, raios e espaçamentos vêm de variáveis CSS em `styles/tokens.css`, redefinidas em `.dark`. Nenhum componente usa cor literal.

| Token | Claro (padrão) | Escuro | Uso |
|---|---|---|---|
| `--bg` | `#f6f6f9` | `#181a1e` | Fundo da página |
| `--surface` | `#ffffff` | `#202528` | Cartões, tabelas, sidebar |
| `--surface-2` | `#eef0f5` | `#2b3035` | Hover, linhas alternadas, campos |
| `--text` | `#363949` | `#edeffd` | Texto principal |
| `--muted` | `#677483` | `#a3bdcc` | Texto secundário |
| `--border` | `#e1e4ec` | `#353b41` | Divisores e contornos |
| `--accent` | `#6c9bcf` / índigo do projeto | idem, +10% de luminosidade | Item ativo, botão primário, anel de progresso |
| `--success` | `#1b9c85` | `#41f1b6` | Publicado, ok |
| `--warning` | `#f7d060` | `#ffbb55` | Pendente, atenção |
| `--danger` | `#ff7782` | `#ff7782` | Falha, destrutivo |

- Os valores são ponto de partida; o contraste mínimo é **AA** nos dois temas (texto 4,5:1; componentes 3:1). Ajuste o token, não o componente.
- **Raios:** `--radius-card: 1.2rem`, `--radius-control: 0.6rem`, `--radius-pill: 999px`.
- **Sombra:** cartões usam sombra suave no claro (`0 2rem 3rem` com 8% de opacidade) e só borda no escuro.
- **Espaçamento:** escala de 4 px (`1 = 4px`); cartões com padding `1.4rem`; vão de grade `1.6rem`.
- **Tipografia:** Inter (variável, empacotada com o app, sem CDN); corpo 14 px, títulos de seção 18–20 px, números de métrica 28 px semibold.
- **Movimento:** transições de 150 a 200 ms; respeitar `prefers-reduced-motion`.

## 5. Tema claro, escuro e sistema

- Três modos: **Claro**, **Escuro** e **Sistema** (segue `prefers-color-scheme`). A escolha fica salva no usuário (`settings`, namespace de aparência).
- A classe `.dark` é aplicada em `<html>` por um script inline no `index.html`, **antes** do React montar, para evitar o flash de tema errado.
- Alternar o tema não recarrega a página nem perde estado.
- Gráficos, skeletons e imagens (logos, marca d'água) precisam de variante para os dois temas.

## 6. Layout e responsividade

```
┌ Topbar ─ seletor de projeto · busca (Ctrl+K) · ⏳ jobs · 🔔 · ☀/☾ · ? · ⏻ ┐
├ Sidebar ┬ Conteúdo (grade de 12 colunas)                  ┬ Coluna lateral ┤
│ ícones  │ cartões de métrica → tabelas → gráficos          │ Atividade       │
│ + texto │                                                  │ Analytics       │
└─────────┴──────────────────────────────────────────────────┴────────────────┘
```

| Largura | Comportamento |
|---|---|
| ≥ 1280 px | Sidebar expandida, conteúdo + coluna lateral |
| 768 a 1279 px | Sidebar recolhida em ícones; coluna lateral desce para baixo do conteúdo |
| < 768 px | Barra inferior (Esteira, Calendário, Comentários, Fila, Mais); cartões em coluna única; tabelas viram lista de cartões |

O Estúdio da Produção e o Editor de timeline são otimizados para desktop; no celular mostram só leitura e aprovação.

## 7. Componentes-chave

| Componente | Descrição | Onde aparece |
|---|---|---|
| `StatCard` | Título, valor, delta e anel de progresso opcional (SVG com `stroke-dasharray`) | Visão Geral, Painel, Receita |
| `DataTable` | Ordenação, filtro, seleção em massa, linhas densas, status como `StatusBadge` | Ideias, Fila, Publicações |
| `StatusBadge` | Cor por estado (`success`, `warning`, `danger`, neutro) **mais ícone/texto**, nunca só cor | Em todo lugar |
| `KanbanBoard` | Colunas por estado da máquina de estados; arrasto válido/inválido com motivo | Esteira |
| `ActivityFeed` | Lista de eventos (ícone, texto, tempo relativo) alimentada por SSE | Coluna lateral |
| `InheritedField` | Campo com selo `Herdado do global` e `Sobrescrever`/`Restaurar` | Configurações do Projeto |
| `SecretField` | Mostra `••••last4`, ações `Substituir` e `Testar conexão`; nunca recebe o valor | Credenciais, provedores |
| `JobProgress` | Barra/porcentagem com `aria-live="polite"` | Cards, painel `⏳` |
| `ConfirmDialog` | Ações destrutivas exigem digitar o nome do recurso | Arquivar/excluir (UI-UX §6.1) |
| `EmptyState` | Ilustração simples, texto e **uma** ação principal | Telas sem dados |
| `HelpPanel` | Painel lateral com o capítulo do manual da rota atual (`?`/`F1`) | Shell |

## 8. Dados e estado

- **Servidor é a fonte da verdade.** Estado remoto vive no TanStack Query; não duplique em store global.
- Chaves de query sempre incluem o `project_id`: `['projects', projectId, 'productions', filtros]`.
- Eventos SSE chamam `queryClient.setQueryData` ou `invalidateQueries`; nada de polling para progresso de job.
- Mutations usam atualização otimista **só** onde a reversão é trivial (aprovar ideia); transições de estado esperam a resposta da máquina de estados.
- Estado de UI local (aba aberta, filtros, colunas) usa `useState`/URL (`?tab=`); preferências do usuário vão para `settings`, não para `localStorage`.
- O cliente da API é **gerado do OpenAPI**; não escreva tipos de resposta à mão.
- Erros seguem RFC 9457 (`problem+json`): mostre `title` e a ação sugerida, nunca o `detail` bruto de exceções.

## 9. Segurança no frontend

- Sem segredos no bundle nem em `localStorage`. A API nunca devolve segredos, só `last4` (ARQUITETURA, credenciais).
- Requisições levam o cookie do token da instância; não existe CORS (ADR-012). Em dev, o proxy do Vite repassa para `127.0.0.1`.
- Conteúdo gerado por IA e comentários de terceiros são renderizados como **texto** (sem `dangerouslySetInnerHTML`). O Markdown do manual passa por sanitização.
- Links externos abrem com `rel="noopener noreferrer"`.

## 10. Acessibilidade

- Tudo opera por teclado; foco visível (anel de 2 px com `--accent`); ordem de tab lógica.
- Kanban com dnd-kit e sensores de teclado; alternativa em **Lista** para quem não usa arrastar.
- Status nunca depende só de cor. Progresso de job usa `aria-live`.
- Alvos de toque de pelo menos 44 px no mobile.
- Atalhos globais: `Ctrl/⌘+K`, `G P`, `G C`, `N`, `A`, `?`/`F1` (UI-UX §1); desativados quando o foco está em campo de texto.

## 11. Textos e internacionalização

- Textos de UI em **português do Brasil**; identificadores e chaves em inglês.
- Strings ficam em um catálogo (`frontend/src/locales/pt-BR.json`), prontas para novos idiomas, mesmo que só o pt-BR exista no início.
- Datas e moedas com `Intl` e o fuso do projeto; valores monetários em USD ou BRL conforme a configuração.
- Erros dizem a causa provável e a ação (UI-UX §6).

## 12. Qualidade e testes

- `pnpm lint`, `pnpm typecheck` e `pnpm test` verdes antes de concluir qualquer tarefa de UI.
- Componentes compartilhados têm teste de comportamento (Testing Library) e verificação de acessibilidade (`jest-axe`).
- Fluxos críticos têm E2E no Playwright: onboarding, criar projeto, aprovar ideia, mover card na Esteira, configurar com herança.
- E2E roda contra backend com **fakes** dos adaptadores; nunca chama provedores reais.
- Revisão de telas com o agente `ui-reviewer` (acessibilidade, claro/escuro, fidelidade a UI-UX).
- Mudou algo visível? Atualize o capítulo do manual (ADR-018).

## 13. Tarefas relacionadas no plano

`F0-T04` (scaffold), `F0-T17a` (shell, tema, cliente da API), `F0-T17b` (onboarding), `F0-T18a`/`F0-T18b` (configurações), `F0-T19` (fila), `F0-T26` (login e sair), `F0-T27` (manual).
