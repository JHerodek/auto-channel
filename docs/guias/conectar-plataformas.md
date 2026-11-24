# Conectar plataformas

> **Etapa final do plano.** Tudo o que está aqui usa contas reais e fica para depois do uso local. Até lá, o app funciona com dados de teste (`autochannel seed-dev`) e a publicação no YouTube é exportada para envio manual.

> Guia de preparação. Os passos de console abaixo foram redigidos a partir do plano, **sem verificar a interface atual**. Antes de cada passo, confirme o nome e a posição das telas no console. Verificado em: [PREENCHER]

## YouTube / Google Cloud

Quem executa: o usuário, na própria conta Google. O executor não acessa contas nem envia formulários.

1. Crie um projeto no Google Cloud (nome sugerido: `auto-channel`). Console: <https://console.cloud.google.com/>
2. Ative a **YouTube Data API v3** e a **YouTube Analytics API** (em APIs e serviços › Biblioteca).
3. Configure a **tela de consentimento OAuth**: tipo externo, nome do app, e-mail de suporte, o link da política de privacidade e o dos termos (site do projeto, F0-T23), e o domínio autorizado.
4. Escopos: `youtube.upload`, `youtube.force-ssl`, `yt-analytics.readonly` e `yt-analytics-monetary.readonly`.
5. **Publique o app ("Em produção")**. Em modo Teste, o refresh token expira em 7 dias.
6. Crie a credencial **ID do cliente OAuth** do tipo **Aplicativo para computador (Desktop app)** e baixe o JSON. **Não versione esse arquivo.** O app guarda `client_id` e `client_secret` cifrados (F1-T23).

Links das políticas (preencher após publicar o site, F0-T23): política de privacidade [PREENCHER] · termos [PREENCHER].

## Auditoria da YouTube API

Respostas prontas para o formulário, em português e em inglês (o formulário está em inglês). Campos marcados com `[PREENCHER]` são do usuário. **Nunca** cole segredos aqui.

**Finalidade do app.** O Auto-Channel é uma ferramenta de produção e publicação de vídeos para os canais do próprio usuário, com revisão humana antes de cada publicação.

**Finalidade do app (en).** Auto-Channel is a production and publishing tool for videos on the user's own channels, with human review before each upload.

**Escopos e necessidade.**
- `youtube.upload`: enviar e agendar os vídeos aprovados pelo usuário.
- `youtube.force-ssl`: publicar e atualizar metadados (título, descrição, thumbnail).
- `yt-analytics.readonly`: ler métricas do canal para o painel de análises.
- `yt-analytics-monetary.readonly`: ler dados de receita para o painel de receita, sem alterá-los.

**Armazenamento.** Os dados ficam no computador do usuário. Os tokens são cifrados localmente (AES-256-GCM). Nenhum servidor do projeto recebe esses dados.

**Revogação.** O usuário revoga o acesso em <https://security.google.com/settings/security/permissions>.

**Sem engajamento artificial.** O aplicativo não cria visualizações, curtidas, comentários nem inscrições falsas.

**Dados de contato e do projeto.** E-mail: [PREENCHER] · ID do projeto no Google Cloud: [PREENCHER].

**Anexos a preparar.**
- URL do site, política de privacidade e termos (F0-T23): [PREENCHER]
- Capturas de tela ou mockups das telas de conexão e publicação (`docs/UI-UX.md`).
- Screencast do fluxo real, depois da F1-T24a (F1-T30).

**Envio.** Enviado em: [PREENCHER] (AAAA-MM-DD).


## TikTok

**Fatos conferidos em 24/11/2026** no *Media Transfer Guide* e na referência de Direct Post do TikTok for Developers:

- Init: `POST https://open.tiktokapis.com/v2/post/publish/video/init/`, com o escopo `video.publish` e 6 pedidos por minuto por token.
- Upload com `source_info.source = "FILE_UPLOAD"`: o init devolve `publish_id` e `upload_url` (válido por 1 hora). `video_size`, `chunk_size` e `total_chunk_count` são enviados sempre.
- Partes de **5 MB a 64 MB**; a última pode chegar a **128 MB**. `total_chunk_count = floor(video_size / chunk_size)`, entre 1 e 1000. Arquivo menor que 5 MB vai inteiro.
- Cada parte é um `PUT` no `upload_url` com `Content-Type: video/mp4`, `Content-Length` (tamanho real da parte) e `Content-Range: bytes {início}-{fim}/{total}`, em ordem.
- Respostas do envio: **206** parte aceita, **201** envio completo, **400** cabeçalho malformado ou `Content-Length` divergente, **403** `upload_url` expirado, **404** tarefa de upload inexistente, **416** progresso diferente do informado.
- Título (legenda) de até **2200 caracteres UTF-16**.
- App sem auditoria: a publicação fica **privada** (`SELF_ONLY`). Sem auditoria, o init de uma conta pública é recusado com `unaudited_client_can_only_post_to_private_accounts`.
- Tokens: o access token vale **2 horas**; o refresh token vale **180 dias** e **é trocado a cada renovação**. O app grava o refresh token novo antes de usar o acesso.

**Ainda não confirmado** (a página de referência não trouxe): URL exata da autorização e do token de OAuth, URL do status (`/v2/post/publish/status/fetch/`) e do `creator_info`. Confirme no console antes de liberar o publicador. **Verificado em:** partes e cabeçalhos, 24/11/2026; endpoints de OAuth e status, pendente.

**Auditoria do app.** Pendente: o passo a passo de solicitação (formulário, o que enviar, prazo) deve ser conferido no TikTok for Developers pelo usuário. Até a aprovação, todo post sai como `SELF_ONLY` e a UI mostra o aviso.

**O que fazer se der erro**
- **403 no envio:** o `upload_url` venceu. O app refaz o init uma vez, sem gastar nova tentativa do job.
- **404 no envio:** a tarefa de upload não existe mais. Publique de novo.
- **400 no envio:** o tamanho da parte não bate com o corpo. Não ocorre com o app; se aparecer, é bug, reporte.
- **`unaudited_client_can_only_post_to_private_accounts`:** a conta ou o app não está auditado. A publicação continua privada.

**Redirect URI.** O relay HTTPS (F5-T03) está pendente de decisão: o console do TikTok precisa aceitar a página do relay. Registre aqui o resultado do teste.

## Instagram (Reels) e Facebook (Página)

**Tipo de login.** A documentação cita dois caminhos: **Facebook Login for Business** e **Business Login for Instagram**. O app não escolhe um padrão: o tipo é informado na conta e os dois têm testes.

**Resultado do spike: pendente (Etapa final).** Só a conta real diz qual caminho funciona.

Roteiro do spike (feito pelo usuário, com a **própria** conta como testador, Business ou Creator ligada a uma Página do Facebook):

1. Criar um app na Meta, com o produto de Instagram, e adicionar a conta como testador.
2. Para **cada** tipo de login, criar um contêiner com `media_type=REELS` e `upload_type=resumable`.
3. Registrar: qual tipo funcionou, o erro exato do outro (texto e código), a data e o link da documentação consultada.
4. Se **nenhum** funcionar, usar o fallback de URL pública temporária (F5-T06) e registrar a decisão no ADR do relay (F5-T03).

**Escopos e limites.** Endpoints, escopos e limites (legenda de 2200 caracteres, até 30 hashtags, duração e tamanho) são conferidos no spike. **Verificado em:** pendente.

**Revisão de app.** Para publicar com contas que não são de testador, a Meta exige revisão dos escopos de publicação. Pendente: o que pedir e como justificar o uso.

**Tokens.** O token de longa duração vale cerca de **60 dias** e é **trocado** antes de vencer (o app renova com 7 dias de folga). Não há `refresh_token` na Meta.

**Limite de publicações.** A Meta limita as publicações por conta a cada 24 horas. O app usa **25** como teto conservador e reagenda quando o limite estoura.

## Facebook (Página)

**Pré-requisitos.** Uma Página do Facebook administrada pelo usuário e um app na Meta com as permissões de Página. Para publicar com contas que não são de testador, a Meta exige revisão dos escopos.

**Escopos pedidos.** `pages_show_list`, `pages_manage_posts` e `pages_read_engagement`. **Verificado em:** pendente (confirmar no spike da Etapa final).

**Token.** O app troca o token do usuário pelo token da **Página** escolhida (lista em `me/accounts`). Publicar na Página exige o token da Página, não o do usuário. O token da Página fica cifrado no cofre.

**Upload e agendamento.** O vídeo sobe em fases (início, partes, finalização). O agendamento é nativo: `published=false`, `video_state=SCHEDULED` e `scheduled_publish_time` em UNIX (UTC), dentro do intervalo aceito pela Meta. Os limites do intervalo (mínimo de alguns minutos e máximo de 30 dias) são **valores conservadores**, a reconfirmar.

**SPIKE: incerto.** Nomes exatos dos campos das fases de upload, formato do link do vídeo e limites de duração. O usuário confirma com uma Página real na Etapa final.

**Cota.** Não há limite diário confirmado; o app usa 10 publicações por dia como teto conservador (ver `politicas-plataformas.md`).

**Erros.** Token expirado ou revogado: reconecte o Facebook. Permissão faltando: a Meta precisa revisar o app. Limite de chamadas: a publicação é tentada de novo.

## X (Twitter): decisão e adaptador desativado

**Status.** Adaptador **desativado**. O registro de publicadores não tem o X, então a matriz mostra as publicações do X como bloqueadas com o motivo "adaptador desativado". A UI mostra "X indisponível".

**Por quê.** A decisão sobre o tier gratuito, o custo por post e o upload de mídia depende do spike F5-T08, que é uma ação do usuário no console do X e nas páginas de preços. Sem essa resposta, não há código de rede para o X.

**Como reabrir.** Responder o roteiro do spike (F5-T08), com data e link de cada resposta, e registrar a decisão nesta seção. Só então o adaptador (F5-T09, passos 1 a 4) é implementado.

**Decisão: pendente** (spike F5-T08 na Etapa final). Data da última revisão: 24/11/2026.

## Quadro-resumo

| Plataforma | Upload | Agendamento nativo | Exige auditoria ou revisão | Cota por conta | Formato |
|---|---|---|---|---|---|
| YouTube | retomável | sim (`publishAt`) | auditoria da API (sem ela, privado) | 10.000 unidades/dia por cliente OAuth | horizontal ou vertical |
| TikTok | `FILE_UPLOAD` em partes | não (o app publica no horário) | auditoria do app (sem ela, `SELF_ONLY`) | 15 publicações/dia (conservador) | vertical 9:16 |
| Instagram | resumable (`rupload`) | não | revisão da Meta para escopos de publicação | 25 em 24 h (conservador) | vertical 9:16 |
| Facebook | fases (início, partes, fim) | sim (`scheduled_publish_time`) | permissões de Página e revisão da Meta | 10/dia (conservador) | vertical 9:16 |
| X | desativado | — | decisão do spike F5-T08 | — | — |

Os limites são conservadores e estão em `politicas-plataformas.md`. Reconfirme antes de publicar como fato.

## Erro → causa → ação

| Erro | Causa | Ação |
|---|---|---|
| TikTok `403` no envio | `upload_url` venceu | O app refaz o init uma vez; se persistir, tente de novo |
| TikTok `404` no envio | tarefa de upload inexistente | Publique de novo |
| TikTok `400` no envio | `Content-Length` diverge da parte | Bug do app: reporte |
| TikTok `unaudited_client_can_only_post_to_private_accounts` | app sem auditoria | A publicação fica privada até a auditoria |
| Instagram token `190` | token expirou ou foi revogado | Reconecte o Instagram |
| Instagram permissão (`10`, `200`) | falta revisão da Meta | Conclua a revisão do app na Meta |
| Instagram limite (`4`, `17`, `32`, `613`) | limite de chamadas | A publicação é reagendada e tentada de novo |
| Facebook token `190` | token da Página revogado | Reconecte o Facebook |
| `publish.no_token_provider` | rede sem OAuth neste código | Aguarde a entrega da rede |
| `quota.exhausted` | cota do dia ou da janela acabou | Reagendamento automático para o horário liberado |
| `publication.seo_invalid` | legenda ou hashtags fora do limite | Ajuste o SEO da rede e agende de novo |
