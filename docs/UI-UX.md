# UI/UX: sitemap, wireframes e fluxos

> Status: proposta v0.1. Complementa `docs/ARQUITETURA.md`. Estrutura do código, tokens de design e componentes: `docs/FRONTEND.md`.

## 1. Princípios de design

- **Produtividade primeiro.** A tela principal de cada projeto é a **esteira de produção (Kanban)**. As ações mais comuns (aprovar, re-renderizar, agendar) ficam a no máximo 1 clique do card.
- **Contexto sempre visível.** O seletor de projeto fica fixo no topo e cada projeto tem sua cor de destaque, vinda do brand kit. Isso evita publicar no canal errado.
- **Configuração isolada.** Nenhum campo parametrizável (chave, modelo, voz, prompt, template, webhook, conexão) aparece fora de **Configurações**. As telas operacionais só *escolhem* entre opções já configuradas.
- **Herança explícita.** Em Configurações do Projeto, cada campo mostra o selo `Herdado do global` com um botão `Sobrescrever` ou `Restaurar herança`.
- **Modo Claro, Escuro e Sistema.** Tokens CSS (`--bg`, `--surface`, `--text`, `--muted`, `--border`, `--accent`, `--success`, `--warning`, `--danger`) redefinidos em `.dark`. A escolha fica salva no usuário e segue `prefers-color-scheme` no modo Sistema. Contraste AA nos dois temas.
- **Acessibilidade:** tudo opera por teclado (Kanban com dnd-kit e sensores de teclado), foco visível e `aria-live` para progresso de jobs.
- **Atalhos:** `Ctrl/⌘+K` (paleta de comandos), `G P` (pipeline), `G C` (calendário), `N` (nova ideia), `A` (aprovar o item em foco).

## 2. Sitemap

```
/login                          Só existe se o login estiver ligado (padrão: desligado; ADR-012)
/onboarding                     Assistente inicial (1º provedor, TTS, perfil de render, 1º projeto)
/help                           Manual do usuário (capítulos, busca offline, tour); /help/:capitulo
/                               Visão Geral (todos os projetos)
/projects                       Lista de projetos
/projects/new                   Assistente de novo projeto
/p/:slug/                       ── Área do Projeto ──
  ├── dashboard                 Painel do canal
  ├── pipeline                  Esteira (Kanban)          ← tela padrão do projeto
  ├── ideas                     Ideias e pautas
  ├── series                    Séries / playlists
  ├── productions/:id           Estúdio da Produção
  │     ├── ?tab=script         Roteiro
  │     ├── ?tab=voice          Narração
  │     ├── ?tab=storyboard     Storyboard (prévia estática + áudio, antes do render)
  │     ├── ?tab=scenes         Cenas (edição rápida por cena)
  │     ├── ?tab=editor         Editor de timeline (aparar, textos, transições, áudio)
  │     ├── ?tab=thumbnails     Thumbnails
  │     ├── ?tab=seo            SEO e metadados (por plataforma)
  │     ├── ?tab=distribution   Distribuição
  │     ├── ?tab=compliance     Conformidade
  │     ├── ?tab=analytics      Retenção (curva do vídeo com marcadores de cena; F4-T02b)
  │     └── ?tab=history        Histórico, versões e logs
  ├── calendar                  Calendário editorial
  ├── distribution              Publicações (fila por plataforma)
  ├── engagement                Comentários (caixa de entrada)
  ├── analytics                 Analytics e insights
  ├── revenue                   Receita (painel de monetização: YouTube, afiliados, patrocínios, produtos)
  ├── strategy                  Estratégia: SEO, horários, ganchos, monetização
  ├── library                   Biblioteca de mídia e marca
  └── settings                  Configurações do Projeto
        ├── general             Geral (nome, nicho, idioma, fuso, público)
        ├── brand               Identidade visual (cores, fontes, logo, marca d'água, intro/outro)
        ├── voice               Voz e narração (provedor, voz, velocidade, estilo)
        ├── ai                  IA e prompts (modelos, prompts, guardrails do nicho)
        ├── video               Templates de vídeo (16:9, 9:16, legendas, transições, trilha)
        ├── thumbnails          Templates de thumbnail
        ├── platforms           Plataformas e conexões (OAuth por rede social)
        ├── automation          Automação e aprovações (nível 0–3, portões)
        ├── schedule            Agendamento (janelas, frequência, fuso)
        ├── monetization        Monetização (links de afiliado, blocos de descrição)
        ├── webhooks            Webhooks do projeto
        ├── credentials         Credenciais e cotas (chaves próprias, cliente OAuth próprio)
        ├── budget              Orçamento: teto mensal do projeto e por provedor, alerta, ação ao estourar; gasto do mês (tabela `budgets`)
        └── danger              Arquivar / exportar / excluir projeto (§6.1)
/queue                          Fila de processamento (jobs com capacidade e backend, limites de taxa, cotas)
/notifications                  Central de notificações
/settings                       ── Configurações Globais ──
  ├── appearance                Aparência (tema Claro/Escuro/Sistema, densidade, idioma)
  ├── providers                 Provedores de IA e chaves globais (Gemini, fallback, TTS, mídia)
  ├── models                    Modelos padrão por tarefa
  ├── voices                    Catálogo de vozes
  ├── prompts                   Prompts padrão (versionados)
  ├── templates                 Templates globais de vídeo e thumbnail
  ├── render                    Render (perfil, encoders; backends `inline` / `agent` / `lambda` e ordem de preferência)
  ├── storage                   Armazenamento (uso por projeto/tipo, cota, retenção, "Limpar cache de mídia")
  ├── system                    Sistema (atalho, iniciar com o Windows, vozes Piper sob demanda)
  ├── security                  Segurança (login opcional: liga/desliga, senha, bloqueio por inatividade, código de recuperação)
  ├── notifications             Notificações e webhooks globais
  ├── usage                     Uso, custos e cotas
  ├── backup                    Backup e restauração
  └── about                     Sobre, versão, licença Apache 2.0, autor, Diagnóstico e reparo
```

## 3. Layout base (shell)

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ◧ Auto-Channel │ [● NutriçãoMente ▾]   🔎 Buscar / Ctrl+K   ⏳3  🔔2  ☀/☾  ?  ⏻ │
├──────────────┬────────────────────────────────────────────────────────────────┤
│ VISÃO GERAL  │                                                                │
│  ▣ Início    │                                                                │
│ PROJETO      │                                                                │
│  ▤ Painel    │                    ÁREA DE CONTEÚDO                            │
│  ▥ Esteira   │                                                                │
│  ✎ Ideias    │                                                                │
│  ☰ Séries    │                                                                │
│  📅 Calendár.│                                                                │
│  ⇪ Publicaç. │                                                                │
│  💬 Coment.  │                                                                │
│  📈 Analytics│                                                                │
│  💲 Receita  │                                                                │
│  🎯 Estratég.│                                                                │
│  🗂 Bibliotec│                                                                │
│  ⚙ Config.   │                                                                │
│ SISTEMA      │                                                                │
│  ⏳ Fila      │                                                                │
│  ⚙ Config. G.│                                                                │
│  ❔ Ajuda     │                                                                │
└──────────────┴────────────────────────────────────────────────────────────────┘
```
- `⏳3` = jobs em execução (abre um painel lateral com progresso em tempo real). `🔔2` = notificações. `☀/☾` = alterna o tema.
- `?` = **ajuda contextual**: abre um painel lateral com o capítulo do manual desta tela (atalho `F1`). O item **Ajuda** da sidebar abre o manual completo (`/help`).
- `⏻` = **Sair**. Menu com:
  - **Encerrar sessão** (só com login ligado): volta para `/login`; jobs em andamento continuam;
  - **Sair do Auto-Channel**: encerra o app por completo, inclusive o processo da bandeja. Se houver render ou upload em andamento, pergunta se deve esperar, pausar ou cancelar.

  Fechar a janela no `X` só minimiza para a bandeja (configurável).
- A sidebar recolhe para ícones. No celular vira barra inferior com 5 itens: Esteira, Calendário, Comentários, Fila e Mais.

## 4. Wireframes por tela

### 4.1 Visão Geral (`/`)

```
┌ Visão Geral ─────────────────────────────────────────── [+ Novo projeto] ┐
│ ┌ Hoje ─────────┐ ┌ Esta semana ──┐ ┌ Custos do mês ─┐ ┌ Cotas ────────┐ │
│ │ 4 p/ aprovar  │ │ 9 agendados   │ │ US$ 3,10 / 20  │ │ YT 3.200/10k  │ │
│ │ 2 falhas      │ │ 6 publicados  │ │ ▓▓░░░░░░ 15%   │ │ TikTok ok     │ │
│ └───────────────┘ └───────────────┘ └────────────────┘ └───────────────┘ │
│ ┌ Receita do mês (todos os projetos) ─ US$ 182,40 · margem US$ 179,30 ─┐ │
│ │ Anúncios 141,20 · Afiliados 31,20 · Patrocínio 10,00   ver detalhes ▸ │ │
│ └───────────────────────────────────────────────────────────────────────┘ │
│ Projetos                                                                 │
│ ┌──────────────────────────────────────────────────────────────────────┐ │
│ │ ● NutriçãoMente   YT·Shorts·IG  │ 2 revisão │ próx: hoje 18:30 │ ↗ +4% │ │
│ │ ● Mistérios BR    YT·TikTok     │ 0 revisão │ próx: amanhã 12h │ ↘ -2% │ │
│ └──────────────────────────────────────────────────────────────────────┘ │
│ Atenção: ⚠ Token do Instagram expira em 3 dias (NutriçãoMente) [Renovar] │
│          ✖ render.assemble falhou: Mistérios BR #42 [Ver] [Tentar de novo]│
│ Render: 🟢 inline (este PC, GPU)  ⚪ agent (F6)  ⚪ lambda (F6)           │
└──────────────────────────────────────────────────────────────────────────┘
```

### 4.2 Esteira de produção (`/p/:slug/pipeline`)

```
┌ Esteira ── Filtros: [Série ▾] [Plataforma ▾] [Responsável ▾]  [+ Gerar ideias] ┐
│ IDEIAS (6)   │ ROTEIRO (2)  │ PRODUÇÃO (3)   │ REVISÃO (2)  │ AGENDADO (4) │ PUBLICADO │
│┌───────────┐ │┌───────────┐ │┌─────────────┐ │┌───────────┐ │┌──────────┐ │┌────────┐│
││Gut-brain  │ ││Inflamação │ ││Smoothie ans.│ ││Snack estr.│ ││Prato 15m │ ││O que é…││
││axis 101   │ ││e mente    │ ││▓▓▓▓░ 62%    │ ││[▶ thumb]  │ ││Qui 18:30 │ ││👁 1,2k  ││
││Série 1 ⭐8 │ ││⚠ guardrail│ ││render 9/15  │ ││16:9 · 9:16│ ││YT·IG     │ ││CTR 6,1%││
││[✓][✕]     │ ││[Revisar]  │ ││🖥 inline     │ ││[Aprovar]  │ ││          │ ││        ││
│└───────────┘ │└───────────┘ │└─────────────┘ │└───────────┘ │└──────────┘ │└────────┘│
│ + 5 cards    │              │                │              │             │ ATENÇÃO (1)│
└────────────────────────────────────────────────────────────────────────────────────┘
```
- Arrastar um card dispara uma **transição válida** da máquina de estados. Arrastos inválidos mostram o motivo. Exemplo: "Revisão → Agendado exige escolher thumbnail".
- O card mostra o progresso do job via SSE, o agente em uso e selos de alerta (guardrail, cota, token).
- Também há visão em **Lista**, com tabela, ordenação e ações em massa (aprovar várias pautas).

### 4.3 Ideias e pautas (`/p/:slug/ideas`)

```
┌ Ideias ───────────────────────────────────────── [Gerar lote ▾] [+ Manual] ┐
│ Gerar lote: Quantidade [10]  Série [Mitos ▾]  Fonte [IA + Tendências ▾] [Gerar]│
│ ┌──┬──────────────────────────────────────┬────────┬───────┬─────────────────┐ │
│ │☐ │ Título / ângulo                      │ Série  │ Score │ Ações           │ │
│ │☐ │ Suplementos são necessários?         │ Mitos  │ 8,4   │ ✓ ✕ ✎ ⇢Série   │ │
│ │☐ │ Jantar para dormir melhor            │ Receit.│ 7,9   │ ✓ ✕ ✎           │ │
│ └──┴──────────────────────────────────────┴────────┴───────┴─────────────────┘ │
│ [Aprovar selecionadas]  [Rejeitar]                                            │
└───────────────────────────────────────────────────────────────────────────────┘
```

### 4.4 Estúdio da Produção (`/p/:slug/productions/:id`)

```
┌ ← Esteira  "Smoothie para reduzir ansiedade"  [REVISÃO]   v3 ▾  [Aprovar ▸ Agendar]┐
│ Roteiro | Narração | Storyboard | Cenas | Editor | Thumbnails | SEO | Distribuição | Conformidade | Histórico │
├───────────────────────────────────────┬──────────────────────────────────────────┤
│  ┌─────────────────────────────────┐  │ CENAS (aba Cenas)                         │
│  │                                 │  │ ┌──┬──────────────┬────────────┬───────┐ │
│  │        PLAYER  [16:9 | 9:16]    │  │ │# │ Narração     │ Visual     │ Ações │ │
│  │                                 │  │ │1 │"Você sabia…" │[mini] calm │🔁 ⬆ 🔒│ │
│  └─────────────────────────────────┘  │ │2 │"Seu intestino│[mini] gut  │🔁 ⬆ 🔒│ │
│  ▶ 00:42 / 01:54   🔊  CC              │ │3 │"Banana e…"   │[mini] ⚠    │🔁 ⬆   │ │
│  ├──┬───┬──┬────┬───┬──┬────┬──┤ timeline│ └──┴──────────────┴────────────┴───────┘ │
│  Trilha ▁▂▃▂▁ (ducking)               │ Cena 3 ▸ termo: [banana smoothie   ] 🔎  │
│                                       │   resultados: [▢][▢][▢][▢]  [Upload clipe]│
│                                       │ [Re-renderizar alteradas (1)]            │
├───────────────────────────────────────┴──────────────────────────────────────────┤
│ Custo desta produção: US$ 0,04 · 18.200 tokens · 0 GB-s · Render: inline 3m12s      │
└──────────────────────────────────────────────────────────────────────────────────┘
```
- **Roteiro:** editor por blocos (gancho, resumo, cenas, CTA), com contagem de tempo estimado por bloco. O relatório de guardrail aparece ao lado. Ações: `Regenerar bloco` e `Comparar versões`.
- **Narração:** player por cena, troca de voz/velocidade (dentro das vozes configuradas) e `Re-sintetizar cena`.
- **Storyboard (F1):** grade de cenas com pôster (frame do clipe ou imagem), legenda e duração. `▶ Tocar storyboard` reproduz a narração e troca os pôsteres no tempo certo, sem render. Trocar um clipe aqui custa zero. Botões `Aprovar storyboard e renderizar` (se o portão estiver ativo) e `Trocar visual`.
- **Editor (F3):** ver §4.4.1.
- **Thumbnails:** 3 variantes lado a lado, com edição do texto (máx. 4 palavras) e escolha da principal.
- **Falha de geração em REVIEW (SEO e Thumbnails):** a máquina de estados não aceita `fail` em REVIEW, então a produção não muda de estado. As abas mostram um aviso (`role="alert"`) derivado do último job `seo.generate`/`thumbnail.generate` da produção em `failed`/`dead` (consulta a `GET /api/v1/jobs?type=…&project_id=…&production_id=…&limit=1`, que o servidor filtra por `payload.production_id` e devolve do mais novo; sem estado novo). Em Thumbnails o aviso convive com `Regenerar thumbnails`; em SEO convive com `Gerar de novo` (`POST …/seo/actions/regenerate`, 202 `{job_id}`; só em REVIEW, senão 409 `seo.regenerate_invalid_state`; desabilitado enquanto o último job `seo.generate` está `queued`/`leased`) e com a edição manual, que salva nova versão. Some quando um job mais novo existe (ou, no SEO, quando há versão salva depois da falha).
- **SEO:** abas por plataforma (YouTube, TikTok, Instagram, Facebook, X) com título, descrição, tags/hashtags, categoria, idioma, `madeForKids` e divulgação de conteúdo sintético. Mostra contador de caracteres com o limite de cada plataforma.
- **Distribuição:** matriz *formato × plataforma* com checkbox, data/hora por destino e status de cada publicação.
- **Conformidade:** checklist (disclaimer, divulgação de IA, licenças de mídia e trilha, originalidade, links de afiliado sinalizados). A aprovação final fica bloqueada enquanto houver item crítico pendente.

### 4.4.1 Editor de timeline (`?tab=editor`)

```
┌ Editor ─ Variante [16:9 ▾]  ↶ ↷   ✂ Dividir (S)  ⌫ Excluir  🧲 Snap  🔍 ─●── │ Salvo ✓ [Renderizar] ┐
├───────────────────────────────────────────────────┬─────────────────────────────────────────┤
│                                                   │ INSPETOR (item selecionado)              │
│              PLAYER (prévia por proxy)            │ Clipe: banana_smoothie.mp4               │
│        ┌───────────────────────────┐              │ Entrada [00:03.20] Saída [00:08.90]      │
│        │   "3 ALIMENTOS"  ← texto  │              │ Ajuste [Cobrir ▾]  Ken Burns [1.0→1.08]  │
│        └───────────────────────────┘              │ Volume do clipe [mudo]                   │
│   ⏮ ◀ ▶ ⏭   00:42.10 / 01:54.00                   │ Transição de saída [Dissolve ▾] [0,5 s]  │
├───────────────────────────────────────────────────┴─────────────────────────────────────────┤
│ 0s     5s     10s     15s     20s     25s     30s     35s     40s  ← régua + playhead ┃        │
│ T  Textos   [3 ALIMENTOS]              [Dica 1]                ┃                             │
│ V  Vídeo    [cena1 ][cena2      ]⧓[cena3  ][cena4    ]⧓[cena5 ]┃   ⧓ = transição             │
│ N  Narração [▁▃▅▃▁▂▅▇▅▃▁▂▃▅▃▁▂▃▅▇▅▃▂▁▂▃▅▃▁▂▃▅▃▂▁▃▅▇▅▃▁▂▃▅▃▁▂]┃                             │
│ M  Trilha   [▁▁▂▁▁▁▂▁▁ (ducking) ▁▁▂▁▁▁▂▁▁▁▂▁▁▁▂▁▁▁▂▁▁▁▂▁▁▁]┃   🔊 -18 dB                  │
│ C  Legendas [auto · palavra a palavra · estilo da marca      ]┃   (geradas, edição pelo texto) │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│ Biblioteca ▸ [Mídia do projeto] [Resultados Pexels] [Textos-preset] [Transições]  ← arrastar │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```
- **Operações:** arrastar a borda apara; `S` divide no playhead; arrastar move (com *snap* em cortes, palavras da narração e marcadores); `Del` exclui e fecha o buraco (*ripple*); `Ctrl+Z`/`Ctrl+Shift+Z` desfaz/refaz; autosave a cada alteração.
- **Textos:** presets do brand kit (título, destaque, lista, CTA) com posição, duração e animação de entrada/saída.
- **Transições:** corte, fade, dissolve, slide e zoom, com duração; os padrões vêm do template de vídeo.
- **Prévia:** proxies de baixa resolução com textos e transições desenhados sobre o player. `Renderizar trecho` gera uma prévia fiel de alguns segundos pelo FFmpeg.
- **Regenerar roteiro ou narração** preserva as edições manuais; cenas em conflito aparecem marcadas para revisão.
- Fora desta versão: keyframes livres, efeitos de cor, chroma key e múltiplas trilhas de vídeo sobrepostas.

### 4.5 Calendário (`/p/:slug/calendar`)

```
┌ Calendário ─ [Mês|Semana|Lista]  ◀ Novembro 2026 ▶   Plataformas: ☑YT ☑Shorts ☑IG ☐X ┐
│ Seg      Ter        Qua      Qui            Sex      Sáb      Dom                    │
│ 16       17         18       19             20       21       22                     │
│          ▮YT 18:30           ▮YT 12:00      ▮IG 19h                                  │
│          ▮Sh 18:45           (janela ideal)                                          │
└──────────────────────────────────────────────────────────────────────────────────────┘
```
Arrastar reagenda. As janelas ideais (Estratégia) ficam destacadas. No painel "Pronto para publicar", as próximas sugestões de horário (F4-T05) preenchem a data com um clique e informam se vêm dos próprios vídeos ou do padrão do nicho. Conflitos de cota da plataforma aparecem com alerta.

### 4.6 Comentários (`/p/:slug/engagement`)

```
┌ Comentários ─ [Novos 12] [Rascunhados 8] [Sinalizados 2] [Respondidos]  Plataforma ▾┐
│ ┌ @maria · YT · "Smoothie…" · há 2h ────────────────────────────────────────────┐ │
│ │ "Posso trocar banana por maçã?"                                              │ │
│ │ IA ▸ "Pode sim, Maria! A maçã também traz fibras…" [✎ editar]                │ │
│ │ [✓ Aprovar e responder]  [↻ Nova sugestão]  [Ignorar]                         │ │
│ └──────────────────────────────────────────────────────────────────────────────┘ │
│ ⚑ Sinalizado (tema sensível): resposta automática bloqueada. Responda manualmente.│
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 4.7 Analytics (`/p/:slug/analytics`)

Período e plataforma no topo. Cards: views, horas assistidas, inscritos, CTR e retenção média. Gráfico de linha (views por dia). Tabela de vídeos ordenável. Detalhe do vídeo com **curva de retenção** e marcadores de cena (mostra em qual cena o público sai). O painel **Insights da IA** traz recomendações aplicáveis, como "Ganchos em forma de pergunta retêm +12% nos primeiros 30 s", com botão `Aplicar ao prompt de roteiro`.

### 4.7.1 Receita (`/p/:slug/revenue`)

```
┌ Receita ─ Período [Este mês ▾]  Moeda [USD ▾]        [⬆ Importar CSV do Studio] [+ Lançamento] ┐
│ Fontes: ● YouTube API (estimado, atualizado 06:10)  ● CSV do Studio  ● Manual                  │
│ ┌ Receita ─────┐ ┌ RPM ────────┐ ┌ CPM ────────┐ ┌ Custos ──────┐ ┌ Margem ──────┐             │
│ │ US$ 182,40   │ │ US$ 2,85    │ │ US$ 6,10    │ │ US$ 3,10     │ │ US$ 179,30   │             │
│ │ ▲ 18% vs mês │ │ ▲ 0,20      │ │ ▼ 0,35      │ │ IA, Veo      │ │ ▲ 17%        │             │
│ └──────────────┘ └─────────────┘ └─────────────┘ └──────────────┘ └──────────────┘             │
│ Receita por dia, empilhada por fonte                                                          │
│  ▁▂▂▃▅▃▂▃▄▅▆▅▄▅▆▇   ■ Anúncios ■ Premium ■ Afiliados ■ Patrocínio ■ Produtos                   │
│ ┌ Por vídeo ───────────────────────────┬────────┬──────┬─────────┬───────────────┐            │
│ │ O que é o eixo intestino-cérebro?    │ 21.400 │ 3,10 │ 66,30   │ custo 0,04    │            │
│ │ Smoothie para reduzir ansiedade      │ 14.900 │ 2,70 │ 40,20   │ custo 0,31    │            │
│ └──────────────────────────────────────┴────────┴──────┴─────────┴───────────────┘            │
│ Outras entradas: Amazon ("Livro intestino") US$ 31,20 · Patrocínio Marca X US$ 10,00          │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```
- **Fontes:**
  - **YouTube API:** automática e diária, só para canais do YPP e se o spike F4-T09 confirmar o acesso;
  - **CSV do Studio:** importação manual, funciona sempre, inclusive para dados antigos;
  - **Lançamento:** afiliados, patrocínios e produtos, que o YouTube não informa.
- Valores do YouTube têm o selo **estimado** e são revisados nos dias seguintes.
- **Canal fora do YPP:** os cards de anúncios mostram "Canal ainda não monetizado" e o progresso para os requisitos (F4-T07). Afiliados e patrocínios continuam funcionando.
- **Margem** = receita − custos do projeto (`usage_records`). Botão para exportar CSV do período.

### 4.8 Estratégia (`/p/:slug/strategy`)

Abas: **Palavras-chave** (clusters, volume relativo, concorrência, botão "virar ideia"), **Horários** (heatmap dia × hora, com o valor de cada célula em texto; células sem dado aparecem como "sem dados"), **Ganchos e CTAs** (biblioteca com desempenho), **Monetização** (estágio atual frente aos requisitos do YPP, fontes de receita sugeridas, biblioteca de afiliados) e **Relatórios** (histórico de análises geradas).

### 4.9 Fila de processamento (`/queue`)

```
┌ Fila ─ [Em execução 3] [Na fila 12] [Falhas 2] [Mortos 0]  Capacidade [Todas ▾] Backend [Todos ▾] ┐
│ Job                  Projeto       Tipo            Capacidade  Tent.  Backend          Progresso │
│ #8812 Smoothie…      NutriçãoMente render.segment  ffmpeg      1/3    inline (este PC) ▓▓▓░ 70%  │
│ #8811 Smoothie…      NutriçãoMente script.generate io          1/5    inline           ⏸ aguarda │
│                                                                       limite gemini: 14:32:05   │
│ #8810 Mistérios #42  Mistérios BR  render.assemble ffmpeg      3/3 ✖  —                erro ▸    │
│ ────────────────────────────────────────────────────────────────────────────────────────────── │
│ Backends de render:  🟢 inline (este PC)  slots 1/1  NVENC                                     │
│                      ⚪ agent  (F6: nenhum registrado)                                          │
│                      ⚪ lambda (F6: desativado)                                                 │
│ Limites:  gemini 12/15 rpm · 980/1.000 rpd     Cotas: YouTube (NutriçãoMente) 3.200/10.000     │
└────────────────────────────────────────────────────────────────────────────────────────────────┘
```
- **Capacidade** mostra o `required_capability` do job (`io`, `ffmpeg`, `gpu`); o filtro ajuda a ver, por exemplo, o que espera GPU (ComfyUI).
- **Backend** usa os mesmos rótulos do código e dos logs (ADR-004/005): `inline` (render no próprio processo, este PC), `agent` (Render Agent remoto, F6) e `lambda` (AWS Lambda, F6). Jobs `io` mostram `inline`.
- Jobs sem ficha de rate limit aparecem como **⏸ aguarda** com o horário da próxima ficha (ADR-003); não contam como tentativa.
- **Aba Agentes** (F6-T01b): aparece ao lado de **Tarefas** só no perfil `hybrid` (`GET /api/v1/system/status` → `deploy_profile`). Tabela de agentes (nome, sistema, GPU, versão, slots, situação `Online`/`Offline`/`Revogado` com texto, visto há). **Novo agente** mostra o token e a chave de assinatura uma única vez, com cópia e a caixa "Já guardei estes dados" obrigatória para fechar; ao fechar, os segredos saem da tela. **Revogar** pede confirmação (`ConfirmDialog`). A aba fica em `?tab=agents`. Atualização por `refetchInterval` de 15 s: o SSE publica só `job.updated`, sem evento de agente (limitação registrada; trocar quando houver `agent.updated`).

### 4.10 Configurações (global e do projeto)

```
┌ Configurações do Projeto: NutriçãoMente ──────────────────────────────────────┐
│ Geral        │ IA e prompts                                                     │
│ Identidade   │ Modelo de roteiro    [gemini-…-flash ▾]   ⓘ Herdado  [Sobrescrever]│
│ Voz          │ Fallback             [Kilo Gateway ▾]      ⓘ Herdado               │
│ ▸ IA/prompts │ Temperatura          [0.7]                 ● Sobrescrito [Restaurar]│
│ Vídeo        │ Prompt de roteiro    [v4 · "Saúde educativo" ▾] [Editar] [Testar] │
│ Thumbnails   │ Guardrails do nicho  ☑ Sem promessas de cura ☑ Disclaimer         │
│ Plataformas  │                      ☑ Sinalizar afirmações sem fonte             │
│ Automação    │                                                                  │
│ Agendamento  │                                       [Descartar] [Salvar]       │
│ Monetização  │                                                                  │
│ Webhooks     │                                                                  │
│ Credenciais  │                                                                  │
│ Orçamento    │                                                                  │
│ Perigo       │                                                                  │
└──────────────┴──────────────────────────────────────────────────────────────────┘
```
- **Geração de vídeo por IA** (global em *Provedores*; sobrescrita em *IA e prompts* do projeto; **não há override por produção**: nela, a escolha é por cena, na aba Cenas ou no Editor): chave liga/desliga; ordem de preferência (ComfyUI local → Veo); cenas automáticas (ex.: só gancho); **ComfyUI** com URL, workflow, resolução e `Testar conexão`, mostrando GPU/VRAM detectadas; **Veo** com modelo, resolução, proporção, duração do clipe, áudio, preço por segundo (editável), limite de segundos por vídeo e teto mensal, com o gasto do mês ao lado.
- Na aba Cenas e no Editor, o botão `Gerar com IA` mostra o provedor e o **custo estimado** ("Veo · 5 s · ~US$ 0,25") e pede confirmação quando o provedor é pago.
- Campos secretos mostram `••••a1b2` e as ações `Substituir` e `Testar conexão`. O valor nunca é exibido.
- `Testar` em prompts abre um *playground* com variáveis do projeto e mostra o custo estimado.
- **Contas conectadas** (`/p/:slug/settings/accounts`, implementado para o YouTube): estado da conta (`Conectada`/`Desconectada`, anunciado por `aria-live`), `Conectar o YouTube` (abre o consentimento do Google em nova aba; a tela consulta o estado a cada 2 s, por até 5 min, com `Cancelar` e `Tentar de novo`) e `Desconectar o YouTube` com confirmação. Erro de cliente OAuth ausente leva às credenciais. Os estados revogada/canal e as demais redes entram com o card de Plataformas abaixo.
- **Plataformas:** um card por rede com status (conectado, expira em X dias, erro), conta conectada, escopos e os botões `Conectar` (OAuth), `Reconectar` e `Desconectar`, além do campo opcional "usar cliente OAuth próprio".

### 4.11 Diagnóstico e reparo (`/settings/about`)

```
┌ Sobre ─ Auto-Channel 0.4.2 · Apache 2.0 · jherodek ──────────────── [Verificar atualizações] ┐
│ Diagnóstico                                                       [Executar diagnóstico]    │
│  ✓ Arquivos do aplicativo (412/412 íntegros)                                                │
│  ✓ Banco de dados (SQLite · integridade ok · migrações em dia)                              │
│  ⚠ FFmpeg: encoder de GPU indisponível, usando CPU                         [Ver detalhes]  │
│  ✓ Chave mestre (cofre do Windows)                                                          │
│  ✖ ComfyUI (http://127.0.0.1:8188) não responde                            [Configurar]    │
│  ✓ Espaço em disco: 48 GB livres                                                           │
│                                                                                             │
│ [Reparar agora]  (preserva projetos, configurações e credenciais)                          │
│ [Exportar pacote de diagnóstico]  (logs e versões, sem segredos)                            │
│ Backup e restauração: Configurações › Backup (§4.11.1)                                      │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

#### 4.11.1 Backup e restauração (`/settings/backup`)

```
┌ Backup ─────────────────────────────────────────────────────────────────────────────────────┐
│ Copie o banco e os arquivos da instalação. As cópias ficam na pasta backups/.               │
│ O que incluir:  (•) Essencial  banco, miniaturas, áudios e músicas                          │
│                 ( ) Completo   todo o armazenamento, inclusive segmentos de vídeo           │
│ [Criar backup agora]     ⏳ Backup enfileirado. A lista será atualizada quando ele terminar. │
│                                                                                             │
│ Backups existentes          (carregando… / erro com [Tentar de novo] / "Nenhum backup ainda") │
│  Arquivo                                    Tamanho     Data                                │
│  autochannel-20261119-110000-data.zip       2,0 MB      19/11/2026 11:00                    │
│                                                                                             │
│ Restaurar de um arquivo                                                                     │
│ [Restaurar de um arquivo…]  só no aplicativo desktop (desativado no navegador, com aviso)   │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
Restaurar: aviso (os dados atuais são guardados em antes-da-restauracao; credenciais só funcionam
no mesmo usuário e computador do Windows) → [Continuar] → digitar RESTAURAR → [Restaurar agora].
Erros: o motivo do problema (ex.: "Motivo: Disco cheio.") e o que fazer, com `role="alert"`.
```

### 4.12 Telas do instalador (Windows)

```
Instalar:      Boas-vindas → Licença (Apache 2.0) → Pasta (no seu usuário; sem admin)
               → Instalando ▓▓▓░ → Concluir [☑ Abrir o Auto-Channel]
               (Atalho, iniciar com o Windows e vozes Piper ficam no app: Configurações › Sistema)

Manutenção:    (instalador com o app já instalado, ou "Modificar" em Aplicativos instalados)
               ( ) Reparar: reinstala os arquivos do app e verifica o banco; mantém seus dados
               ( ) Desinstalar

Desinstalar:   Seus dados (projetos, vídeos, configurações):
               (•) Manter, para reinstalar depois
               ( ) Remover tudo  [☑ Fazer backup antes em: C:\Users\…\Documentos ▸]
               ⚠ Ao remover tudo, credenciais salvas não poderão ser recuperadas.
```

### 4.13 Manual do usuário (`/help`)

```
┌ Ajuda ─ 🔎 [Buscar no manual…            ]                      [▶ Refazer tour]  [Versão 0.4.2] ┐
│ SUMÁRIO                      │ Primeiros passos › Seu primeiro vídeo                             │
│ ▸ Primeiros passos           │                                                                   │
│   • Instalação e atualização │ 1. Gere ideias em **Ideias › Gerar lote** …                       │
│   • Seu primeiro vídeo  ◀    │    [captura de tela]                                              │
│ ▸ Projetos e configurações   │ 2. Aprove a pauta. O vídeo avança sozinho na **Esteira** …        │
│ ▸ Produção (roteiro, voz,    │                                                                   │
│   storyboard, editor)        │ ⓘ Dica: no Storyboard você troca imagens sem esperar o render.    │
│ ▸ Publicação e plataformas   │                                                                   │
│ ▸ Comentários e analytics    │ Nesta página: Gerar ideias · Aprovar · Revisar · Agendar          │
│ ▸ Receita e monetização      │                                                                   │
│ ▸ Vídeo por IA (ComfyUI/Veo) │ ← Instalação                         Projetos e configurações →  │
│ ▸ Segurança, backup e reparo │                                                                   │
│ ▸ Solução de problemas / FAQ │ Esta página ajudou?  [👍] [👎]   (fica só no seu PC)              │
│ ▸ Glossário                  │                                                                   │
└──────────────────────────────┴───────────────────────────────────────────────────────────────────┘
```
- **Busca offline** em títulos e texto. Os resultados destacam o trecho encontrado.
- **Ajuda contextual (`?` ou `F1`):** painel lateral com o capítulo da tela atual. Links "Saiba mais" nos campos de Configurações levam à seção certa.
- **Tour de primeiro uso** (pode ser pulado) e checklist "Primeiro vídeo" na Visão Geral até ser concluído.
- **Solução de problemas** aponta para o Diagnóstico (§4.11) e para os erros mais comuns (cota do YouTube, token expirado, render falhou, disco cheio).
- O feedback 👍/👎 é guardado localmente; nada é enviado.

### 4.14 Segurança e login (`/settings/security`) e tela de login

```
┌ Configurações › Segurança ────────────────────────────────────────────────────────────┐
│ Exigir login ao abrir o Auto-Channel        [ ○ Desligado ]   (padrão)                │
│                                                                                       │
│ ── ao ligar ──────────────────────────────────────────────────────────────────────── │
│ Senha            [••••••••]   Confirmar [••••••••]   (mín. 8 caracteres)              │
│ Bloquear após    [30 ▾] minutos sem uso                                               │
│ Código de recuperação: XXXX-XXXX-XXXX-XXXX   [Copiar]  ⚠ Guarde agora; não será        │
│                                                       mostrado de novo.               │
│ [Trocar senha]  [Gerar novo código]  [Encerrar todas as sessões]                      │
│ ⓘ O login protege o acesso ao app. Suas credenciais de API continuam guardadas no     │
│   cofre do Windows; esquecer a senha não as apaga.                                    │
└───────────────────────────────────────────────────────────────────────────────────────┘

┌ Auto-Channel ───────────────────────────────┐
│            ◧ Auto-Channel                   │
│  Senha   [                    ]  [Entrar]   │
│  Esqueci a senha → usar código de recuperação│
│  ⓘ Tarefas agendadas continuam rodando.      │
└─────────────────────────────────────────────┘
```
- Ligar o login exige criar a senha e confirmar que o código de recuperação foi guardado. Desligar exige a senha atual.
- Com o login ligado, tentativas erradas aumentam o tempo de espera (1, 2, 4… min).
- **Bloqueio por inatividade** leva à tela de login sem interromper jobs, agendamentos ou uploads.
- **Senha e código esquecidos:** o manual explica `Auto-Channel.exe --reset-login`, que só funciona na conta do Windows dona dos dados.

## 5. Fluxos do usuário

### 5.1 Onboarding
1. Boas-vindas. Por padrão não há conta nem senha: o app é do usuário do Windows (ADR-012), e a chave mestre é criada e guardada automaticamente no cofre do Windows.
2. Benchmark rápido e escolha do perfil de render (720p ou 1080p, GPU detectada).
3. Configurar o provedor de IA (chave do Gemini) com `Testar conexão`.
4. Escolher o TTS padrão.
5. Criar o primeiro projeto (fluxo 5.2).
6. Opcional: ativar o login (Configurações › Segurança). **Desligado por padrão.**
7. Oferta do tour de primeiro uso e do checklist "Primeiro vídeo" (ligados ao manual em `/help`).

### 5.2 Criar projeto (assistente em 5 passos)
1. **Canal:** nome, nicho, idioma, fuso, público-alvo e tom de voz. A IA propõe uma descrição do canal.
2. **Identidade:** cores, fontes e logo, ou geração assistida de paleta e tipografia.
3. **Voz:** escolher uma voz com prévia de áudio.
4. **Plataformas:** conectar YouTube e as demais redes (OAuth), definir formatos por rede.
5. **Automação:** nível (0–3), janelas de publicação, frequência e orçamento mensal.

Ao concluir, o usuário pode **gerar o primeiro lote de 10 ideias** e cai na Esteira.

### 5.3 Da ideia à publicação (caminho feliz, nível 1)
`Gerar ideias` → aprovar a pauta (✓ no card) → o sistema gera roteiro, guardrail, voz, mídia, render 16:9/9:16, SEO e thumbnails (o card avança sozinho, com progresso) → notificação "pronto para revisão" → o usuário abre o Estúdio, ajusta e aprova → escolhe a data (sugestão de janela ideal) → **Agendado** → upload (YouTube com `publishAt`) → **Publicado** → coleta de analytics em D+1, D+7 e D+28.

### 5.4 Ajustar uma cena
Estúdio, aba Cenas → selecionar a cena → trocar o termo, escolher outro resultado ou fazer upload → `Re-renderizar alteradas`. Só o segmento e a montagem são refeitos, e a nova versão aparece no seletor `v4`.

### 5.4.1 Edição fina na timeline
Estúdio, aba Editor → aparar o início da cena 2 arrastando a borda → `S` para dividir a cena 4 e excluir o trecho → arrastar o preset "Destaque" para a trilha de textos e digitar "3 ALIMENTOS" → escolher `Dissolve 0,5 s` entre as cenas 2 e 3 → conferir na prévia → `Renderizar`. Só os segmentos afetados e as junções são refeitos.

### 5.5 Conectar uma rede social
Config. do Projeto → Plataformas → `Conectar` → consentimento OAuth na plataforma → retorno → o sistema valida escopos e conta, salva o token criptografado e exibe o status. Se faltar escopo ou auditoria (ex.: TikTok só privado), aparece um aviso explicando a limitação.

### 5.6 Falha e recuperação
Um job falha → card na coluna **Atenção** + notificação → `Ver` abre o log do passo com o erro legível → `Tentar de novo` (mesmo passo), `Trocar provedor e tentar` ou `Editar e tentar`. Os passos já concluídos não são refeitos.

### 5.7 Moderar comentários
Notificação "8 respostas rascunhadas" → Comentários → revisar, editar se necessário → `Aprovar e responder`, uma a uma ou em lote nos não sinalizados.

## 6. Estados vazios, carregamento e erro

- **Vazio:** cada tela mostra uma ação principal, por exemplo "Nenhuma ideia ainda · [Gerar 10 ideias]".
- **Carregamento:** *skeletons*; spinners só para ações curtas.
- **Erros** sempre com causa provável e ação, como "Cota do YouTube esgotada para hoje · reagendado para 00:05 PT".
- **Toasts** para confirmações. Ações destrutivas usam diálogo com o nome do recurso digitado.

### 6.1 Arquivar, exportar e excluir

| Recurso | Arquivar (reversível) | Excluir definitivamente |
|---|---|---|
| Produção | Ação `Arquivar` → estado `ARCHIVED`; some do Kanban e fica na lista "Arquivadas", com `Restaurar` | Só a partir de "Arquivadas": `Excluir` apaga a produção, seus artefatos e arquivos locais. **Não remove** vídeos já publicados nas plataformas (avisado no diálogo) |
| Projeto | `projects.status = archived`; para agendador, comentários e coletas | Config. do Projeto › Perigo: oferece `Exportar` (zip com configurações, roteiros e metadados, **sem credenciais**), exige digitar o nome e apaga o projeto em cascata. Credenciais do projeto são destruídas |
| Ideia | `Rejeitar` (status `rejected`) | `Excluir` direto (sem artefatos) |
| Conta do YouTube | `Desconectar` (Estúdio › Pronto para publicar ou Configurações do Projeto › Contas conectadas, com confirmação): revoga o token no Google (falha de rede não bloqueia), apaga o segredo do cofre e marca a conta `disconnected`; reconectar o mesmo canal a reativa | Não há exclusão da linha (as publicações apontam para ela). Vídeos já agendados no YouTube seguem agendados; envios pendentes falham com aviso de reconexão. Grava `audit_logs` (`social_account.disconnect`) |

Não existe estado `DELETED`: a exclusão é física (com `audit_logs` registrando quem, quando e o quê, sem conteúdo). Uma produção em `SCHEDULED`/`PUBLISHING` precisa ser cancelada antes de arquivar.
