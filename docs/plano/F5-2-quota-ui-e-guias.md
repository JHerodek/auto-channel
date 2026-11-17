# F5, Omnichannel (parte 2): spike do X, publisher do X, QuotaMeter por plataforma, tela Publicações, guias e manual

> Leia primeiro [README.md](README.md), o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md) e as regras da [parte 1](F5-1-publishers.md) (nunca publicar de verdade; só `MockTransport`/cassetes sem segredo; APIs de plataformas mudam). Tarefas: F5-T08 a F5-T13.

---

### F5-T08 · SPIKE X: tier gratuito atual e permissão de upload de mídia
**Branch:** `docs/f5-t08-x-spike` · **Tempo:** ~2 h (4 passos) · **Depende de:** F5-T03
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (X) e §10 (riscos), `docs/guias/conectar-plataformas.md`. **Ação do usuário** (console do X e preços). Peça revisão ao `platform-compliance`.
**Resultado observável:** uma decisão **escrita e datada**: o publisher do X será implementado (T09) ou ficará desativado e documentado.

> **O que a pesquisa de 17/11/2026 mostrou (fontes secundárias; **não** decide nada):** blogs apontam que o tier gratuito para novos desenvolvedores acabou e que o X migrou para cobrança por uso em 2026, com preço por post e **sem preço listado para os endpoints de mídia**; a autenticação do upload aparece como OAuth 1.0a em alguns guias e OAuth 2.0 (escopo `media.write`) em outros. **Tudo isso é incerto até o usuário conferir a página oficial de preços e a de autenticação em docs.x.com.** O endpoint de upload fragmentado descrito na documentação oficial é `/2/media/upload` com `initialize`, `{id}/append`, `{id}/finalize` e `GET` de status ([guia oficial](https://docs.x.com/x-api/media/quickstart/media-upload-chunked)); tutoriais antigos usam o formato por parâmetro `command=`.

**Passo 1 — Roteiro de verificação (arquivo: `docs/guias/conectar-plataformas.md`; ~40 min)**
Crie a seção "X (Twitter): spike" com a lista que o usuário vai responder, **cada resposta com data e link**:
1. Existe plano **gratuito** que permita criar post **com mídia (vídeo)** hoje? Qual o limite mensal?
2. Se for pago/por uso: qual o **custo por post** e **por upload de mídia**? Cabe no orçamento zero do projeto (premissa do plano)?
3. O upload de vídeo exige **OAuth 1.0a** ou aceita **OAuth 2.0 com PKCE** (escopos tweet.write, media.write, users.read e offline.access)?
4. O console aceita `redirect_uri` HTTPS do relay (T03)?
5. Tamanho/duração máximos de vídeo e de cada parte do upload fragmentado?
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Ação do usuário: responder (~45 min)**
O usuário consulta o console e as páginas oficiais e informa as respostas **com os links**. O executor transcreve fielmente; resposta "não sei" fica como **"Incerto"** e vira pergunta pendente. **Nunca** completar com palpite.

**Passo 3 — Teste mínimo opcional, só se o usuário pedir (~30 min)**
Se houver acesso, **um** teste manual do usuário (não do executor) de `initialize` de mídia com a conta dele, só para provar a permissão. O executor **não** posta nada. O resultado (código HTTP e texto do erro, **sem tokens**) é transcrito.

**Passo 4 — Decisão (arquivo: `docs/guias/conectar-plataformas.md`; ~25 min)**
Escreva a seção "Decisão": **Implementar** (com a autenticação escolhida e o custo aceito) **ou Não implementar** (adaptador desativado: `PublisherRegistry` devolve `publisher.not_available`, a UI mostra "X indisponível: <motivo>"). Inclua data e quem decidiu. O T09 só segue se for **Implementar**.
**Verifique:** a seção "Decisão" existe e tem data; `python scripts/check_docs.py` → consistente.
**Fechamento:** marcar `- [x] **F5-T08**` · commit: `docs(x): decisão do spike sobre tier gratuito e upload de mídia`.

---

### F5-T09 · Publisher X (só se o spike aprovar)
**Branch:** `feat/f5-t09-x-publisher` · **Tempo:** ~6 h (5 passos) · **Depende de:** F5-T01 (o spike F5-T08 roda na Etapa final, então o adaptador nasce desativado)
**Leia antes:** a seção "Decisão" do T08 (**se for "Não implementar", pule os passos 1 a 4 e execute só o passo 5**), [guia oficial de upload fragmentado do X](https://docs.x.com/x-api/media/quickstart/media-upload-chunked) (reconfirme no dia).
**Resultado observável:** aprovado: com o X simulado, um post com vídeo é publicado. Não aprovado: o adaptador está desativado, documentado e testado.

**Passo 1 — Validação e texto (arquivo: `publishers/x/publisher.py`; ~50 min)**
`validate`: texto ≤ 280 caracteres (ou o limite do plano decidido no T08), vídeo dentro dos limites registrados no T08. Teste em tabela: 281 caracteres → `["text_too_long"]`.
**Verifique:** `uv run pytest tests/unit/publishers/x/test_validate.py -q` → verde.

**Passo 2 — Autenticação conforme a decisão (arquivo: `publishers/x/auth.py`; ~90 min)**
Implemente **só** a que o T08 registrou: OAuth 2.0 PKCE (relay do T03, `state` com porta, escopos registrados, renovação por `refresh_token`) **ou** OAuth 1.0a (assinatura HMAC-SHA1 por requisição; teste com os vetores conhecidos da especificação, **sem** chaves reais). Credencial `x` cifrada; `social_accounts` (`platform="x"`).
Teste `MockTransport`: troca/renovação (PKCE) ou cabeçalho `Authorization` com os parâmetros esperados (1.0a).
**Verifique:** `uv run pytest tests/integration/publishers/x/test_auth.py -q` → verde.

**Passo 3 — Upload fragmentado (arquivo: `publishers/x/media.py`; ~110 min)**
Fluxo da documentação oficial: `POST /2/media/upload/initialize` (tipo `video/mp4`, `total_bytes`, categoria de mídia de vídeo, **confira os nomes dos campos**) → `POST /2/media/upload/{id}/append` por parte (`segment_index` 0,1,2…) → `POST /2/media/upload/{id}/finalize` → `GET` de status até `succeeded` (respeitando `check_after_secs`). Partição reaproveita `plan_chunks` (T04) com **partes ≤ 4 MB** por padrão (relatos de `413` com partes maiores; **SPIKE**: confirme o limite atual).
Testes `MockTransport`: 3 partes com `segment_index` 0..2; `finalize` com processamento pendente → espera e termina; falha na parte 2 → reenvia só a parte 2.
**Verifique:** `uv run pytest tests/unit/publishers/x/test_media.py -q` → verde.

**Passo 4 — Criar o post (arquivo: `publishers/x/publisher.py`; ~60 min)**
`POST /2/tweets` com `text` e `media.media_ids=[id]`. Sem agendamento nativo (`native_schedule=False`): o agendador do app publica (T01). Mapa de erros → pt-BR (limite de uso/créditos esgotados → reagendar, token inválido → reconectar).
Teste: fluxo completo com `MockTransport`; o `external_id` do post é gravado; **nenhum** host fora de `api.x.com`.
**Verifique:** `uv run pytest tests/unit/publishers/x -q` → verde.

**Passo 5 — Fechamento (ou desativação) (~30 min)**
- **Aprovado:** gate do backend · revisão do `platform-compliance` e do `security-auditor` · commit: `feat(x): publisher com upload fragmentado`.
- **Não aprovado:** nenhum código de rede; teste de que `PublisherRegistry.get("x")` levanta `publisher.not_available` e que a matriz de distribuição (T01) marca X como `blocked` com o motivo do T08; commit: `docs(x): adaptador desativado conforme o spike`.
Marcar `- [x] **F5-T09**` em ambos os casos.

---

### F5-T10 · QuotaMeter por plataforma e reagendamento automático (generaliza a F1-T24b)
**Branch:** `feat/f5-t10-quota-platforms` · **Tempo:** ~6 h (5 passos) · **Depende de:** F5-T01, F1-T24b
**Leia antes:** `publishers/quota.py` e `tests/unit/publishers/test_quota.py` (F1-T24b), `docs/ARQUITETURA.md` §5.5.
**Resultado observável:** o **mesmo** QuotaMeter da F1 decide por plataforma, sem código duplicado, e a publicação é reagendada sozinha quando o limite acaba.

> **Não duplique:** estenda `QuotaRule`/`check`/`reserve` existentes; **não** crie `QuotaMeterTikTok`. O que muda é a **tabela de regras** (dados) e a **chave** de cota.

**Passo 1 — Regras como dados (arquivo: `publishers/quota.py`; ~80 min)**
Acrescente ao lado de `YOUTUBE` as regras abaixo. **Cada número vem da documentação oficial no dia; registre "Verificado em <data>" e o link ao lado do valor.** Onde não houver limite documentado, use `None` e o limite vira um teto **conservador configurável**:

| Plataforma | Unidade da cota | Valor inicial | Observação |
|---|---|---|---|
| youtube | unidades/dia | 10.000 (já existe) | não mudar |
| tiktok | publicações/dia por conta | **SPIKE**: confirme no Content Posting API | também limite de requisições por minuto |
| instagram | publicações/24 h por conta | **SPIKE**: confirme o número atual na documentação de Content Publishing | a Meta documenta um teto por conta |
| facebook | publicações/dia (Página) | **SPIKE** | um blog cita 30/dia; **não use sem confirmar** |
| x | posts/mês e créditos | conforme o T08 | cobrança por uso, se aplicável |

```python
QuotaRule(platform="instagram", daily_limit=<valor confirmado>, costs={"publish": 1}, reset_tz="UTC", window="rolling_24h")
```
Campo novo `window` (`calendar_day` | `rolling_24h`): o YouTube vira dia à meia-noite do Pacífico; o Instagram usa janela móvel de 24 h (**confirme**).
**Verifique:** `uv run pytest tests/unit/publishers/test_quota.py -q` → os testes do YouTube **continuam verdes sem alteração**.

**Passo 2 — Janela móvel, função pura (arquivo: `publishers/quota.py`; ~70 min)**
`check` com `window="rolling_24h"`: conta os usos nas últimas 24 h e, se cheio, `next_available_at` = instante em que o uso mais antigo sai da janela.
Exemplo: limite 25, 25 usos entre 08:00 e 20:00; agora = 21:00 → `allowed=False`, `next_available_at` = 08:00 do dia seguinte + o tempo do uso mais antigo.
Testes em tabela com `now` fixo.
**Verifique:** testes passam.

**Passo 3 — Chave de cota por conta (arquivo: `publishers/quota.py`; ~60 min)**
A chave: YouTube por **cliente OAuth** (projeto do Google Cloud, como na F1); TikTok/Instagram/Facebook por **conta social** (`social_accounts`); X por **app**. `used(...)` lê `usage_records` (métricas `quota_units` com `provider` da plataforma) pela janela da regra.
Teste de integração: duas contas do Instagram têm cotas independentes; dois projetos com o **mesmo cliente** YouTube compartilham.
**Verifique:** `uv run pytest tests/integration/publishers/test_quota_keys.py -q` → verde.

**Passo 4 — Reagendamento automático em `publish.upload` (arquivo: `pipeline/publish.py`; ~80 min)**
Já existe para o YouTube (F1-T24b); generalize para o despacho do T01: sem cota → `run_after = next_available_at` **sem gastar tentativa**; publicação ganha o aviso "cota esgotada; reagendado para <hora local>"; evento `quota.exhausted` no SSE (com a plataforma); se havia `scheduled_at` anterior ao horário liberado → `last_error="agendamento perdido"` e pede ação. Plataforma com **agendamento nativo** e cota esgotada: **não** envie (o agendamento nativo também consome cota do envio).
Teste com `FakePublisher` de 2 plataformas: uma sem cota é adiada, a outra publica.
**Verifique:** `uv run pytest tests/integration/pipeline/test_publish_quota.py -q` → verde.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · `grep -rn "class Quota" backend/src` → **uma** classe de cota · remover `# TODO(F5-T10)` do T01 · marcar `- [x] **F5-T10**` · commit: `feat(publishers): QuotaMeter por plataforma com janela móvel e reagendamento`.

---

### F5-T11 · Tela Publicações
**Branch:** `feat/f5-t11-publications-ui` · **Tempo:** ~6 h (5 passos) · **Depende de:** F5-T01
**Leia antes:** `docs/UI-UX.md` (rota `/p/:slug/distribution`), `docs/FRONTEND.md` §7 (`DataTable`, `StatusBadge`, `JobProgress`), componentes da F0-T19.
**Resultado observável:** a rota `/p/:slug/distribution` lista as publicações por plataforma, com status, cota e ações.

**Passo 1 — API de listagem (arquivo: `api/distribution/router.py`; ~60 min)**
`GET /projects/{project_id}/publications?platform=&status=&limit=&cursor=` (`Page`, ordem `scheduled_at` desc), com `title` da produção, `platform`, `format`, `status`, `scheduled_at`, `url`, `last_error`, `quota_units_used`. `GET /projects/{project_id}/platforms` → contas conectadas com `status`, `capabilities` e **uso de cota** (`used`/`limit`/`resets_at`). `POST /publications/{id}/actions/cancel` (só `queued`/`scheduled_remote`; cancela o job) e `…/actions/retry` (só `failed`).
**Verifique:** teste de API: cancelar publicação `published` → 409; filtro por plataforma.

**Passo 2 — Tabela por plataforma (arquivos: `frontend/src/features/distribution/PublicationsPage.tsx`, `PublicationsTable.tsx`; ~110 min)**
`DataTable` com colunas: Produção, Plataforma (ícone **e** nome), Formato, Status (`StatusBadge` com texto), Agendada para (fuso do projeto), Link (abre com `rel="noopener noreferrer"`), Erro. Filtros por plataforma/status na URL. Tempo real: `job.updated`/`publication.updated` por SSE invalidam a consulta; nada de polling.
**Verifique:** testes: filtro `platform=tiktok` mostra só TikTok; status `failed` exibe o erro (texto do `title`, não o `detail` bruto).

**Passo 3 — Cartões de conta e cota (arquivo: `…/distribution/AccountsPanel.tsx`; ~80 min)**
Um cartão por conta: `StatusBadge` (conectada/expirando/erro/revogada), **barra de cota** (`aria-valuenow`) com "reinicia às <hora local>", botão **Reconectar** quando `revoked`. Aviso fixo para TikTok sem auditoria ("seus posts ficam privados até a auditoria") e para plataformas sem agendamento nativo ("o app precisa estar aberto no horário").
**Verifique:** testes de componente; `jest-axe` sem violações.

**Passo 4 — Ações (arquivo: `…/distribution/PublicationActions.tsx`; ~50 min)**
**Cancelar** e **Tentar de novo** com `ConfirmDialog`; desabilitados com o motivo conforme o status. Estado vazio (`EmptyState`): "Nenhuma publicação ainda" com uma ação "Ir para a Esteira".
**Verifique:** testes: cancelar chama o endpoint e a linha atualiza; botão desabilitado em `published`.

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · claro e escuro conferidos · `# TODO(F5-T13)` do capítulo do manual · revisão do `ui-reviewer` · marcar `- [x] **F5-T11**` · commit: `feat(distribution): tela Publicações com cotas por conta e ações`.

---

### F5-T12 · Guia de conexão por plataforma
**Branch:** `docs/f5-t12-connect-guides` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T04, F5-T05
**Leia antes:** `docs/guias/conectar-plataformas.md` (as seções do YouTube, do spike do X e do Instagram/Facebook já escritas), `docs/adr/0013-oauth-relay.md` (T03).
**Resultado observável:** um passo a passo **técnico** por rede social, que alguém sem contexto consegue seguir, com data de verificação e link oficial em cada exigência.

> Este é o guia **técnico**; o manual do usuário (T13) o resume em linguagem de usuário. **Cada fato sujeito a mudança** (limites, escopos, exigência de app review) leva "Verificado em <data>" e o link oficial. **Nunca** inclua chave, token ou `client_secret` reais, nem capturas de tela com eles.

**Passo 1 — TikTok (arquivo: `docs/guias/conectar-plataformas.md`; ~60 min)**
Seção: criar app no TikTok for Developers, produtos (Login Kit e Content Posting API), escopos pedidos (`video.upload`, `video.publish`), `redirect_uri` do relay (T03), **auditoria do app** (sem ela, só `SELF_ONLY`; como pedir e o que enviar), limites de publicação e de tamanho (com data). Incluir "O que fazer se der erro" (403 `upload_url` expirado, 404 tarefa inexistente).
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Instagram e Facebook (mesmo arquivo; ~70 min)**
Seção: conta Business/Creator + Página, app Meta, tipo de login que funcionou no spike (T05), escopos, **app review** (o que pedir e como justificar o uso), modo de desenvolvimento vs. produção, tokens de longa duração, limite de publicações por dia. Fallback da URL pública temporária (T06): quando usar, risco, como ligar, como desligar.
**Verifique:** cada exigência tem data e link oficial.

**Passo 3 — X (mesmo arquivo; ~40 min)**
Resuma a **Decisão** do T08 e, se "Implementar", o passo a passo (app, autenticação escolhida, custo aceito); se "Não implementar", explique por quê e como reabrir a decisão.
**Verifique:** a seção cita a data da decisão.

**Passo 4 — Quadro-resumo e solução de problemas (mesmo arquivo; ~60 min)**
Tabela comparativa: plataforma × (upload usado, agendamento nativo, exige auditoria/review, cota, formato aceito). Lista "Erro → causa → ação" com os erros que os publishers mapeiam (T04, T05, T07, T09).
**Verifique:** a tabela tem uma linha por plataforma implementada.

**Passo 5 — Fechamento (~20 min)**
Revisão do `platform-compliance` (fatos e políticas) e do `security-auditor` (nada sensível exposto) · `grep -rniE "client_secret|access_token|AIza" docs/guias/conectar-plataformas.md` → só nomes de campo · atualizar `docs/README.md` só se o arquivo mudar de status (peça ao responsável pelo índice) · marcar `- [x] **F5-T12**` · commit: `docs(guias): conexão por plataforma (TikTok, Instagram, Facebook, X)`.

---

### F5-T13 · Manual: conectar e publicar em cada plataforma
**Branch:** `docs/f5-t13-manual-platforms` · **Tempo:** ~3 h (4 passos) · **Depende de:** F5-T12, F0-T27
**Leia antes:** `docs/manual/publicacao-youtube.md` (F1-T31, como modelo), `docs/guias/conectar-plataformas.md`, os `# TODO(F5-T13)` do código (`grep -rn "TODO(F5-T13)"`), ADR-018.
**Resultado observável:** capítulos em linguagem de usuário, abertos pelo `?`/`F1` na tela Publicações e em Configurações › Plataformas.

**Passo 1 — Capítulo "Publicações" (arquivo: `docs/manual/publicacoes.md`; ~70 min)**
Front matter: `id: publicacoes`, `title: Publicações`, `route: /p/:slug/distribution`, `order: <após publicacao-youtube>`. Conteúdo: o que é a matriz de distribuição, como agendar em várias redes ao mesmo tempo, o que significam os status e a barra de cota, **o que fazer quando a cota acaba** (reagendamento automático) e por que o app precisa estar aberto no horário nas redes sem agendamento nativo.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Capítulo "Conectar redes sociais" (arquivo: `docs/manual/conectar-redes.md`; ~80 min)**
Um bloco curto por rede (TikTok, Instagram, Facebook, X se implementado): o que você precisa ter (conta Business/Creator, Página, app), como conectar (botão **Conectar** → navegador → voltar ao app), o que esperar (TikTok: posts privados até a auditoria; Instagram/Facebook: revisão da Meta), como **revogar** o acesso. Linguagem sem jargão e **sem** repetir o guia técnico; link para o guia técnico só no fim ("para quem quer os detalhes").
**Verifique:** os links resolvem (`check_docs.py`).

**Passo 3 — Solução de problemas (arquivo: `docs/manual/solucao-de-problemas.md`; ~40 min)**
Acrescente: "A publicação ficou privada", "Cota esgotada", "A conta aparece como revogada", "O Instagram recusou o vídeo". Cada um com a ação.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 4 — Fechamento (~15 min)**
`grep -rn "TODO(F5-T13)"` → **nenhum resultado** · remover de `MANUAL_EXEMPT` (em `scripts/check_docs.py`) as rotas que agora têm capítulo (peça ao responsável se o arquivo estiver em edição) · marcar `- [x] **F5-T13**` · commit: `docs(manual): publicações e conexão com as redes sociais`.
