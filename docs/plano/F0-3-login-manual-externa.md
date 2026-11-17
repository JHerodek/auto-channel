# F0, Fundação (parte 3): login opcional, Sair, manual e trilha externa do YouTube

> Leia primeiro [README.md](README.md). Tarefas: F0-T22 a F0-T27. As tarefas T25 a T27 pressupõem as partes [1](F0-1-base.md) e [2](F0-2-fila-e-ui.md). As tarefas T22 a T24 **não têm código** e dependem de ações do usuário em contas externas. Elas ficam na **Etapa final** do plano (`docs/PLANO-DESENVOLVIMENTO.md`), depois do uso local.

---

## Login opcional, Sair e manual

### F0-T25 · Login opcional no backend (ADR-012)
**Branch:** `feat/f0-t25-optional-login` · **Tempo:** ~7 h (7 passos) · **Depende de:** F0-T07, F0-T09
**Leia antes:** `docs/ARQUITETURA.md` §6 (bloco "Usuário local único"), ADR-012, `docs/MODELO-DADOS.md` (`users`, `sessions`).
**Resultado observável:** com o login desligado (padrão) nada muda; ligado, a API exige sessão; `autochannel reset-login` desliga.

**Passo 1 — Senhas e código de recuperação (arquivo: `api/auth/passwords.py`; ~50 min)**
```bash
cd backend && uv add argon2-cffi
```
```python
_hasher = PasswordHasher()   # argon2id por padrão
def hash_password(p: str) -> str: return _hasher.hash(p)
def verify_password(h: str, p: str) -> bool: ...   # False em VerifyMismatchError
def generate_recovery_code() -> str: ...           # 4 grupos de 5 chars base32: "K7QF2-M9XPA-3TWBC-HJ6ND"
```
Regras de senha: mínimo 8 caracteres (`DomainError("auth.weak_password", …, 422)`). Teste: hash ≠ senha; verifica certo/errado; o código de recuperação tem o formato `XXXXX-XXXXX-XXXXX-XXXXX` e dois códigos diferem.
**Verifique:** `uv run pytest tests/unit/api/auth -q` → verde.

**Passo 2 — Modelo `Session` e migração (arquivo: `db/models/session.py`; ~40 min)**
Campos: `token_hash` (SHA-256 hex, único), `created_at`, `last_seen_at`, `expires_at`, `revoked_at` (nulo). (Os campos de login em `users` já existem da T07.) Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 3 — Serviço de autenticação (arquivo: `api/auth/service.py`; ~120 min)**
Funções (todas recebem `now`):
- `enable_login(password) -> recovery_code` (grava `password_hash`, `recovery_code_hash`, `login_enabled=True`; **o código volta uma única vez**);
- `disable_login(password)` (exige a senha; apaga todas as sessões);
- `change_password(old, new)`;
- `login(password, now) -> session_token` — espera progressiva: as 3 primeiras falhas não bloqueiam; da 4ª em diante `locked_until = now + min(5 * 2**(n-4), 900)` segundos (5, 10, 20, … até 15 min); enquanto bloqueado → `DomainError("auth.locked", …, 429)` com `retry_after`; sucesso zera `failed_attempts`;
- `recover(code)` — desliga o login e apaga as sessões (e invalida o código usado);
- `regenerate_recovery_code(password)`.
O token de sessão é aleatório (`secrets.token_urlsafe(32)`); no banco guarda-se só o SHA-256.
Testes em tabela: 4 erros seguidos → 5º tentativa (mesmo com a senha certa) dentro dos 5 s → 429; passados os 5 s → sucesso e contador zerado.
**Verifique:** `uv run pytest tests/integration/api/auth -q` → verde.

**Passo 4 — Exigir sessão só se o login estiver ligado (arquivos: `api/auth/middleware.py`, `api/security.py`; ~70 min)**
Depois do token da instância (T09): se `users.login_enabled`, exige o cookie `ac_session` (`HttpOnly; SameSite=Strict`) válido: não revogado, `expires_at` no futuro e `now - last_seen_at <= auto_lock_minutes`; cada requisição válida atualiza `last_seen_at`. Isentos: `/healthz`, `/api/v1/session/bootstrap`, `/api/v1/auth/status`, `/api/v1/auth/login`, `/api/v1/auth/recover`. Falta de sessão → 401 `auth.session_required`.
Teste (matriz): login desligado → `GET /api/v1/projects` 200 sem sessão; ligado → 401 sem sessão, 200 com; sessão ociosa por 31 min → 401.
**Verifique:** testes de matriz passam; **toda a suíte existente continua verde** (login desligado por padrão).

**Passo 5 — Endpoints (arquivo: `api/v1/auth.py`; ~60 min)**
`GET /auth/status` → `{"login_enabled": bool, "authenticated": bool}`; `POST /auth/login` (`{"password"}` → `204` + cookie); `POST /auth/logout`; `POST /auth/enable` (`{"password"}` → `{"recovery_code": "…"}`); `POST /auth/disable`; `POST /auth/change-password`; `POST /auth/recovery-code` (regenera); `POST /auth/recover` (`{"code"}`).
**Verifique:** teste de fluxo completo: enable → logout → login errado (401) → login certo (204) → disable.

**Passo 6 — CLI `reset-login` (arquivos: `autochannel/cli.py`, `pyproject.toml`; ~50 min)**
```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autochannel")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("reset-login", help="Desliga o login local")
    serve = sub.add_parser("serve"); serve.add_argument("--port", type=int, default=8000)
    ...
```
`reset-login` abre o banco, define `login_enabled=False`, zera `failed_attempts`/`locked_until`, apaga as sessões e imprime "Login desligado." (`serve` chama `server.serve` da T09). Em `pyproject.toml`: `[project.scripts] autochannel = "autochannel.cli:main"`.
Teste: com login ligado num banco temporário, `main(["reset-login"])` → `login_enabled == False`.
**Verifique:** `uv run autochannel reset-login --help` → mostra a ajuda.

**Passo 7 — Garantias de segurança (arquivo: `tests/integration/api/auth/test_no_leak.py`; ~40 min)**
Senha de teste `"CANARY-pass-9999"`: nem a resposta, nem o log (`caplog`), nem o banco (`password_hash` não a contém em texto) revelam a senha ou o código de recuperação, exceto o `recovery_code` devolvido **uma vez** por `enable`/`regenerate`.
**Fechamento:** gate do backend · atualizar `docs/MODELO-DADOS.md` se algo mudou · marcar `- [x] **F0-T25**` · commit: `feat(auth): login opcional com argon2id, sessões, recuperação e reset-login`. Peça revisão ao agente `security-auditor`.

---

### F0-T26 · UI: Sair, `/login` e Configurações › Segurança
**Branch:** `feat/f0-t26-auth-ui` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T25, F0-T18a
**Leia antes:** `docs/ARQUITETURA.md` §6 (botão Sair), `docs/UI-UX.md` (`/login`, `/settings/security`).

**Passo 1 — Backend: desligar o app (arquivos: `api/v1/system.py`, `autochannel/server.py`; ~50 min)**
`POST /api/v1/system/shutdown` → `202`. Chama um `ShutdownController` guardado em `app.state` (`request_shutdown()` marca `uvicorn.Server.should_exit = True`); o lifespan da T15 encerra o worker de forma graciosa. Nos testes injete um controller falso e afirme que foi chamado **uma vez**.
**Verifique:** teste de API passa (a requisição sem token continua 401).

**Passo 2 — Guarda de autenticação no frontend (arquivos: `src/features/auth/AuthGuard.tsx`, `LoginPage.tsx`; ~70 min)**
`GET /auth/status`: se `login_enabled && !authenticated` → redireciona para `/login`. `LoginPage`: campo de senha, mensagem de erro (`title`), e, em 429, contagem regressiva a partir de `Retry-After`. Um *handler* global de erros do TanStack Query leva a `/login` em qualquer 401 `auth.session_required`.
**Verifique:** teste: status `login_enabled=true, authenticated=false` → mostra o formulário.

**Passo 3 — Menu `⏻` (arquivos: `src/features/auth/PowerMenu.tsx`; ~60 min)**
Substitui o botão desabilitado da T17a. Itens: **Encerrar sessão** (só com login ligado → `POST /auth/logout` → `/login`) e **Sair do Auto-Channel** (`ConfirmDialog` → `POST /system/shutdown` → tela "Auto-Channel encerrado. Pode fechar esta aba."). Se existir `window.autochannel?.quit` (ponte do Electron, F2-T06), chame-a em vez do `POST`.
**Verifique:** teste: com login desligado o menu só mostra "Sair do Auto-Channel".

**Passo 4 — `ConfirmDialog` (arquivos: `src/components/ConfirmDialog.tsx`, teste; ~40 min)**
Usa o `Dialog` do shadcn; foco preso e Esc fecha; prop opcional `requireText` (exigir digitar o nome do recurso, para a F0-T10/UI-UX §6.1).
**Verifique:** `pnpm test -- ConfirmDialog` → verde.

**Passo 5 — Configurações › Segurança (arquivo: `src/features/settings/security/SecurityPage.tsx`; ~100 min)**
`/settings/security`: (a) interruptor "Exigir senha ao abrir" → pede a senha nova → `POST /auth/enable` → mostra o **código de recuperação uma única vez** (cópia + caixa "Já guardei o código" obrigatória para fechar); (b) trocar senha; (c) minutos de bloqueio por inatividade (`auto_lock_minutes`, via `PATCH /me`); (d) gerar novo código; (e) desligar (pede a senha).
**Verifique:** teste do fluxo "ligar" com `fetch` mockado: o código aparece uma vez e some depois de confirmar.

**Passo 6 — Fechamento (~20 min)**
Gate do frontend e do backend · `# TODO(F0-T27)` manual (Segurança e login) · marcar `- [x] **F0-T26**` · commit: `feat(auth): UI de login, menu Sair e configurações de segurança`.

---

### F0-T27 · Infra do manual (ADR-018)
**Branch:** `feat/f0-t27-manual-infra` · **Tempo:** ~7 h (6 passos) · **Depende de:** F0-T17a
**Leia antes:** `docs/ARQUITETURA.md` §6.1, `docs/FRONTEND.md` §9 (sanitização), `docs/UI-UX.md` §2 (sitemap).
**Resultado observável:** `/help` lista capítulos com busca offline; o botão `?` e a tecla `F1` abrem o capítulo da tela atual.

**Passo 1 — Capítulos iniciais (arquivos: `docs/manual/*.md`; ~60 min)**
Front matter obrigatório em cada capítulo:
```markdown
---
id: primeiros-passos
title: Primeiros passos
route: /onboarding
order: 10
---
# Primeiros passos
…
```
Crie 4 capítulos curtos (pt-BR): `primeiros-passos` (`/onboarding`), `visao-geral` (`/`), `projetos` (`/projects`), `fila` (`/queue`). Cada um com 3 a 6 parágrafos explicando a tela **como ela é hoje**. Capítulos das telas ainda inexistentes ficam para as tarefas das próximas fases.
**Verifique:** `ls docs/manual` → 4 arquivos; todos com `id`, `title`, `route`, `order`.

**Passo 2 — Script de build do manual (arquivos: `frontend/scripts/build-manual.mjs`, `package.json`; ~90 min)**
```bash
cd frontend && pnpm add -D gray-matter && pnpm add minisearch react-markdown rehype-sanitize remark-gfm
```
O script lê `../docs/manual/*.md`, valida o front matter (falha com mensagem clara se faltar campo), e grava `src/generated/manual.json`: `{ "chapters": [{id, title, route, order, markdown}], "searchIndex": <MiniSearch.toJSON()> }` indexando `title` e o texto. Scripts: `"build:manual": "node scripts/build-manual.mjs"`, `"predev": "pnpm build:manual"`, `"prebuild": "pnpm build:manual"`, `"pretest": "pnpm build:manual"`. Adicione `src/generated/` ao `.gitignore` e ao `.prettierignore`/ESLint ignore.
**Verifique:** `pnpm build:manual` → cria o JSON com 4 capítulos.

**Passo 3 — Página `/help` (arquivos: `src/features/help/HelpPage.tsx`, `ChapterView.tsx`, `useManual.ts`; ~100 min)**
Rotas `/help` e `/help/:capitulo`. Sumário lateral ordenado por `order`; `ChapterView` renderiza com `react-markdown` + `remarkGfm` + `rehypeSanitize` (**sem** `dangerouslySetInnerHTML`); busca com `MiniSearch.loadJSON` e resultados clicáveis, tudo offline.
**Verifique:** teste: buscar "fila" lista o capítulo `fila`; um capítulo com `<script>` no Markdown **não** executa nem aparece como HTML.

**Passo 4 — Ajuda contextual `?`/`F1` (arquivos: `src/features/help/HelpPanel.tsx`, `src/hooks/useHotkey.ts`; ~90 min)**
Escolhe o capítulo pela rota atual: o `route` do capítulo que for o **prefixo mais longo** de `location.pathname` (ex.: `/queue?status=dead` → `fila`); sem correspondência, abre o índice. Painel lateral (não sai da tela), foco gerenciado, Esc fecha. Atalhos `?` e `F1`, **desativados** quando o foco está em `input`, `textarea`, `select` ou elemento `contenteditable`. Ative o botão `?` da topbar (T17a).
**Verifique:** testes: em `/queue`, `?` abre o capítulo `fila`; digitando `?` dentro de um `input` nada abre.

**Passo 5 — `check_docs.py` valida o manual (arquivo: `scripts/check_docs.py`; ~60 min)**
Acrescente à verificação: (a) cada `docs/manual/*.md` tem front matter com `id`, `title`, `route`, `order`; (b) `id` único; (c) cada rota **folha do sitemap** (`docs/UI-UX.md` §2) tem capítulo cuja `route` é igual **ou prefixo** dela, **exceto** as da lista `MANUAL_EXEMPT` no topo do script (rotas ainda sem tela implementada; a lista **só pode encolher**: cada tarefa de UI das próximas fases remove as suas). Preencha a `MANUAL_EXEMPT` com todas as rotas atuais sem capítulo. Implemente o parse do sitemap com regex sobre o bloco de código da §2 (linhas que começam com `/` ou `├──`/`└──` + caminho).
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`; remover um capítulo de teste faz o script falhar (restaure depois).

**Passo 6 — Fechamento (~20 min)**
Gates do frontend; `python scripts/check_docs.py` · atualizar `docs/README.md` (`manual/` de 📝 para ✅ parcial) · escrever, nos capítulos, o que as `# TODO(F0-T27)` deixadas pedirem (onboarding, configurações, fila, segurança) · marcar `- [x] **F0-T27**` · commit: `feat(help): manual dentro do app com busca offline e ajuda contextual`.

---

## Trilha externa YouTube (sem código; Etapa final do plano)

> **Quem faz:** o usuário (precisa entrar no Google Cloud e no GitHub). O executor prepara os textos e os arquivos; **não** acessa contas, **não** envia formulários e **não** faz push sem o usuário pedir.

### F0-T22 · Google Cloud: projeto, APIs, cliente OAuth, consentimento "Em produção"
**Tempo:** ~1 h (4 passos) · **Depende de:** — · **Executor:** usuário, guiado pela ficha

**Passo 1 — Criar o roteiro no guia (arquivo: `docs/guias/conectar-plataformas.md`; ~25 min)**
Crie a seção "YouTube / Google Cloud" com os passos abaixo numerados, em pt-BR, e a data de verificação (`Verificado em 17/11/2026`) com o link oficial de cada tela:
1. Criar um projeto no Google Cloud (nome sugerido: `auto-channel`).
2. Ativar **YouTube Data API v3** e **YouTube Analytics API** (APIs e serviços › Biblioteca).
3. Configurar a **tela de consentimento OAuth**: tipo externo, nome do app, e-mail de suporte, links da política de privacidade e dos termos (da F0-T23), domínio autorizado.
4. Escopos: `youtube.upload`, `youtube.force-ssl`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly`.
5. **Publicar o app ("Em produção")**. Em modo Teste o *refresh token* expira em 7 dias.
6. Criar a credencial **ID do cliente OAuth** do tipo **Aplicativo para computador (Desktop app)**; baixar o JSON (**não versionar**; o app guarda `client_id`/`client_secret` cifrados, F1-T23).
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Ação do usuário: criar o projeto e ativar as APIs (~15 min)**
O usuário executa os itens 1 e 2. **Confirmação:** o usuário responde que a YouTube Data API v3 aparece como "Ativada".

**Passo 3 — Ação do usuário: consentimento e escopos (~15 min)**
Itens 3 a 5. Só avance depois da F0-T23 ter as URLs da política e dos termos (se ainda não existirem, deixe os campos e volte). **Confirmação:** a tela mostra o status "Em produção".

**Passo 4 — Ação do usuário: credencial Desktop e fechamento (~10 min)**
Item 6. O usuário guarda o JSON **fora do repositório**. Marque `- [x] **F0-T22**` quando o usuário confirmar. Nunca peça nem cole o conteúdo do JSON no chat.

---

### F0-T23 · Site estático (GitHub Pages) com política de privacidade e termos
**Branch:** `feat/f0-t23-site` · **Tempo:** ~5 h (5 passos) · **Depende de:** F0-T01

**Passo 1 — Estrutura e página inicial (arquivos: `site/index.html`, `site/styles.css`; ~60 min)**
HTML simples, sem framework nem CDN, `lang="pt-BR"`, responsivo, modo escuro por `prefers-color-scheme`. Conteúdo: o que é o Auto-Channel (app desktop, local, código aberto Apache 2.0), links para política, termos e GitHub, e a frase exigida pela API do YouTube: "O Auto-Channel usa os Serviços de API do YouTube".
**Verifique:** abrir `site/index.html` no navegador (`start site/index.html` no Windows) e conferir os dois temas.

**Passo 2 — Política de privacidade (arquivo: `site/privacy.html`; ~90 min)**
Seções obrigatórias: (1) quem somos e contato (e-mail do autor, de `CLAUDE.md`); (2) **dados que o app acessa** via Google/YouTube (canal, vídeos, métricas de Analytics, comentários) e **para quê**; (3) **onde ficam**: só no computador do usuário, tokens cifrados, **nenhum servidor do projeto recebe esses dados**; (4) não vendemos nem compartilhamos; (5) retenção e como apagar (desinstalar com "remover tudo"); (6) **revogar o acesso**: link `https://security.google.com/settings/security/permissions`; (7) declaração de que o app segue a **Política de Dados de Usuário dos Serviços de API do Google** (incluindo os requisitos de Uso Limitado) e os **Termos de Serviço dos Serviços de API do YouTube**, com link para a **Política de Privacidade do Google** (`https://policies.google.com/privacy`); (8) data da última atualização. Sem juridiquês exagerado; o usuário valida.
**Verifique:** os 8 itens presentes (`grep -c "<h2" site/privacy.html` → 8).

**Passo 3 — Termos e página reservada do relay OAuth (arquivos: `site/terms.html`, `site/oauth/index.html`; ~50 min)**
`terms.html`: uso do software "no estado em que se encontra" (Apache 2.0), responsabilidade do usuário pelo conteúdo publicado e pelo cumprimento das regras de cada plataforma, uso responsável (sem engajamento artificial). `oauth/index.html`: página reservada com o texto "Autorização concluída. Você já pode voltar ao Auto-Channel." e **nenhum** script que leia ou envie parâmetros (a lógica do relay vem na F5-T03).
**Verifique:** os links entre as páginas funcionam (clique em todos).

**Passo 4 — Publicação (arquivos: `.github/workflows/pages.yml`, `site/.nojekyll`; ~50 min)**
```yaml
name: Pages
on:
  push: { branches: [main], paths: ["site/**"] }
  workflow_dispatch:
permissions: { contents: read, pages: write, id-token: write }
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: { name: github-pages, url: "${{ steps.deployment.outputs.page_url }}" }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with: { path: site }
      - id: deployment
        uses: actions/deploy-pages@v4
```
**Ação do usuário:** Settings › Pages › Source = "GitHub Actions"; fazer o merge na `main`. O executor **não** faz push. **Confirmação:** o usuário informa a URL publicada.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 5 — Registrar as URLs (arquivo: `docs/guias/conectar-plataformas.md`; ~20 min)**
Anote as URLs da política e dos termos na seção do YouTube (passo 3 da F0-T22) e no `README.md` da raiz.
**Fechamento:** marcar `- [x] **F0-T23**` (somente quando o site estiver no ar) · commit: `docs(site): site estático com política de privacidade, termos e página do relay OAuth`.

---

### F0-T24 · Enviar o formulário de auditoria da YouTube API
**Tempo:** ~1 h (3 passos) · **Depende de:** F0-T22, F0-T23 · **Executor:** usuário envia; o executor prepara o material

**Passo 1 — Rascunho das respostas (arquivo: `docs/guias/conectar-plataformas.md`; ~30 min)**
Na seção "Auditoria da YouTube API", escreva (pt-BR e **também em inglês**, que é o idioma do formulário) respostas prontas para copiar: finalidade do app (ferramenta de produção e publicação de vídeos para os **próprios canais do usuário**, com revisão humana), cada escopo e por que é necessário (upload e agendamento; gerenciar comentários; leitura de analytics; receita), como os dados são armazenados (locais, cifrados), como o usuário revoga o acesso, e confirmação de que não há automação de engajamento artificial. Marque com `[PREENCHER]` o que só o usuário sabe (e-mail, ID do projeto). **Nunca** escreva segredos.
**Verifique:** nenhuma ocorrência de `client_secret` ou chave real no arquivo (`grep -in "client_secret\|AIza" docs/guias/conectar-plataformas.md` → nada além de nomes de campo).

**Passo 2 — Lista de anexos (mesmo arquivo; ~20 min)**
Liste o que anexar: URL do site, política, termos; capturas de tela ou mockups das telas de conexão e publicação (`docs/UI-UX.md`); e, depois da F1-T24a, o screencast do fluxo real (F1-T30).

**Passo 3 — Ação do usuário: enviar e registrar (~10 min)**
O usuário envia o formulário oficial. **Confirmação:** o usuário informa a data de envio; registre-a em `docs/guias/conectar-plataformas.md` ("Enviado em AAAA-MM-DD") e marque `- [x] **F0-T24**`.
