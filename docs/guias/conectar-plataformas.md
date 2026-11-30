# Conectar plataformas

> **Etapa final do plano.** Tudo o que está aqui usa contas reais e fica para depois do uso local. Até lá, o app funciona com dados de teste (`autochannel seed-dev`) e a publicação no YouTube é exportada para envio manual.

> Guia de preparação. Os passos de console abaixo foram redigidos a partir do plano, **sem verificar a interface atual**. Antes de cada passo, confirme o nome e a posição das telas no console. Verificado em: [PREENCHER]

## YouTube / Google Cloud

Quem executa: o usuário, na própria conta Google. O executor não acessa contas nem envia formulários.

1. Crie um projeto no Google Cloud (nome sugerido: `auto-channel`). Console: <https://console.cloud.google.com/>
2. Ative a **YouTube Data API v3** e a **YouTube Analytics API** (em APIs e serviços › Biblioteca).
3. Configure a **tela de consentimento OAuth**: tipo externo, nome do app, e-mail de suporte, o link da política de privacidade e o dos termos (site do projeto, F0-T23), e o domínio autorizado.
4. Escopos (decisão de 30/11/2026, autorização incremental): na **1ª conexão**, só `youtube.upload`. `youtube.force-ssl` e `yt-analytics.readonly` só quando o usuário ativar comentários, coleta ou análises. `yt-analytics-monetary.readonly` só quando o usuário ativar a receita. Confira no formulário de verificação do app o que ele exige para cada escopo sensível ou restrito.
5. **Publique o app ("Em produção")**. Em modo Teste, o refresh token expira em 7 dias.
6. Crie a credencial **ID do cliente OAuth** do tipo **Aplicativo para computador (Desktop app)** e baixe o JSON. **Não versione esse arquivo.** O app guarda `client_id` e `client_secret` cifrados (F1-T23).

Links das políticas (site do projeto, F0-T23; troque `<usuario>` pelo usuário do GitHub depois de publicar): política de privacidade `https://<usuario>.github.io/Auto-Channel/privacy.html` (inglês: `.../en/privacy.html`) · termos `https://<usuario>.github.io/Auto-Channel/terms.html` (inglês: `.../en/terms.html`).

## Auditoria da YouTube API

Respostas prontas para o formulário, em português e em inglês (o formulário está em inglês). Campos marcados com `[PREENCHER]` são do usuário. **Nunca** cole segredos aqui.

**Finalidade do app.** O Auto-Channel é uma ferramenta de produção e publicação de vídeos para os canais do próprio usuário, com revisão humana antes de cada publicação.

**Finalidade do app (en).** Auto-Channel is a production and publishing tool for videos on the user's own channels, with human review before each upload.

**Escopos e necessidade.** (pt) Escopos pedidos de forma incremental, só quando a função correspondente é ativada:
- `youtube.upload`: enviar e agendar os vídeos aprovados pelo usuário. Pedido na primeira conexão.
- `youtube.force-ssl`: publicar e atualizar metadados (título, descrição, thumbnail) e ler comentários para responder. Pedido ao ativar comentários.
- `yt-analytics.readonly`: ler métricas do canal para o painel de análises. Pedido ao ativar análises.
- `yt-analytics-monetary.readonly`: ler dados de receita para o painel de receita, sem alterá-los. Pedido ao ativar receita.

**Scopes and necessity (en).** Scopes are requested incrementally, only when the matching feature is turned on:
- `youtube.upload`: upload and schedule videos the user has approved. Requested at first connection.
- `youtube.force-ssl`: update video metadata (title, description, thumbnail) and read comments to reply to them. Requested when comments are enabled.
- `yt-analytics.readonly`: read channel metrics for the analytics panel. Requested when analytics are enabled.
- `yt-analytics-monetary.readonly`: read revenue data for the revenue panel, without changing it. Requested when revenue is enabled.

**Armazenamento.** Os dados ficam no computador do usuário. Os tokens são cifrados localmente (AES-256-GCM). Nenhum servidor do projeto recebe esses dados.
**Storage (en).** Data stays on the user's computer. Tokens are encrypted locally (AES-256-GCM). No server operated by the project receives this data.

**Retenção.** Os dados da API são atualizados ou apagados conforme a política de dados do usuário dos Serviços de API do Google. Ao desconectar ou revogar o acesso, os dados da API são apagados. (Job de expiração: [PREENCHER quando a tarefa for feita].)
**Retention (en).** API data is refreshed or deleted in line with the Google API Services User Data Policy. When the user disconnects or revokes access, the API data is deleted. (Expiry job: [to be filled when the task is done].)

**Revogação.** O usuário revoga o acesso em <https://security.google.com/settings/security/permissions>.
**Revocation (en).** The user revokes access at <https://security.google.com/settings/security/permissions>.

**Sem engajamento artificial.** O aplicativo não cria visualizações, curtidas, comentários nem inscrições falsas.
**No artificial engagement (en).** The application does not create fake views, likes, comments, or subscriptions.

**Divulgação de afiliado.** Quando um vídeo tem link de afiliado, o app exige o aviso na descrição, e o usuário também fala ou mostra o aviso na tela. Segue as regras da FTC e do CONAR.
**Affiliate disclosure (en).** When a video has an affiliate link, the app requires the disclosure in the description, and the user also states or shows it on screen, following FTC and CONAR rules.

**Dados de contato e do projeto.** E-mail usado no formulário (não é publicado no site): [PREENCHER] · ID do projeto no Google Cloud: [PREENCHER].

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

**Ainda não confirmado** (a página de referência não trouxe): URL exata da autorização e do token de OAuth, URL do status (`/v2/post/publish/status/fetch/`) e do `creator_info`. Confirme no console antes de liberar o publicador. **Verificado em:** partes e cabeçalhos, anotado em 24/11/2026 por quem escreveu este guia; a revisão de 25/11/2026 **não conseguiu abrir** `developers.tiktok.com` para reconferir, então trate também esses valores como **não verificados** até a F5-T26. Endpoints de OAuth e status: pendente.

**Auditoria do app.** Pendente: o passo a passo de solicitação (formulário, o que enviar, prazo) deve ser conferido no TikTok for Developers pelo usuário. Até a aprovação, todo post sai como `SELF_ONLY` e a UI mostra o aviso.

**O que fazer se der erro**
- **403 no envio:** o `upload_url` venceu. O app refaz o init uma vez, sem gastar nova tentativa do job.
- **404 no envio:** a tarefa de upload não existe mais. Publique de novo.
- **400 no envio:** o tamanho da parte não bate com o corpo. Não ocorre com o app; se aparecer, é bug, reporte.
- **`unaudited_client_can_only_post_to_private_accounts`:** a conta ou o app não está auditado. A publicação continua privada.

**Redirect URI.** O relay HTTPS (F5-T03) está pendente de decisão: o console do TikTok precisa aceitar a página do relay. Registre aqui o resultado do teste.

## Instagram (Reels)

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

**Limite de publicações.** Há um limite de publicações por conta (**SPIKE:** a Meta deve confirmar o número e a janela). O app usa **25** como teto conservador e reagenda quando o limite estoura.

## Facebook (Página)

**Verificado em:** 24/11/2026, sem acesso ao site da Meta nesta sessão (`developers.facebook.com` não resolvia). Nada abaixo foi conferido na documentação oficial. Os valores abaixo são os que o código assume (F5-T07); **cada um é SPIKE** e precisa de confirmação na documentação oficial e na conta real antes de liberar o publicador. Links oficiais a conferir: [Graph API: vídeo e Reels de Página](https://developers.facebook.com/docs/video-api) e [permissões](https://developers.facebook.com/docs/permissions).

**Pré-requisitos.** Conta do Facebook que administra a Página, app Meta (o mesmo do Instagram, se houver) e permissão de publicação na Página. **SPIKE:** a exigência de revisão do app para contas que não são de testador precisa ser confirmada na Meta.

**Fluxo assumido pelo código (SPIKE: incerto nos nomes):**
1. `POST /{page-id}/video_reels` com `upload_phase=start`: devolve `video_id` e `upload_url`.
2. `POST {upload_url}` no host de upload, com `Authorization: OAuth <token da Página>`, `offset: 0` e `file_size`, com os bytes do vídeo.
3. `POST /{page-id}/video_reels` com `upload_phase=finish`, `video_id` e `description`. Publica agora (`video_state=PUBLISHED`) ou agenda na própria Meta (`video_state=SCHEDULED` e `scheduled_publish_time`, em segundos UNIX, UTC).
4. Acompanhamento: `GET /{video_id}?fields=status` até `video_status=ready`.

**Token da Página.** O login do usuário lista as Páginas que ele administra (`/me/accounts`). Publicar na Página usa o **token da Página** escolhida, não o do usuário. O app guarda esse token cifrado e nunca o mostra. **SPIKE:** confirmar a validade do token da Página.

**Agendamento nativo.** A Meta publica no horário, sem o app aberto. O app só agenda dentro do intervalo permitido. **SPIKE:** o app assume entre **10 minutos e 75 dias** à frente; confirme os limites atuais.

**Formato e limites assumidos (SPIKE):** Reel vertical 9:16, de 3 s a 90 s, até 1 GB. **Suposição (SPIKE):** o app usa 5000 caracteres e 10 hashtags (`seo_rules`) como teto; confirme o limite da Meta. O app envia a legenda como descrição.

**Permissões assumidas (SPIKE):** `pages_show_list`, `pages_manage_posts` e `pages_read_engagement`. **O que o usuário deve testar:** se a publicação de Reels exige outra permissão, e se o app precisa de revisão para contas que não são de testador.

**Cota.** O app usa **10 publicações por dia por Página** como teto conservador e reagenda quando o limite estoura. **SPIKE:** confirmar o limite oficial; não tome o número como válido sem a fonte.

**O que fazer se der erro**
- **Erro 190 (token):** o token da Página expirou ou foi revogado. Reconecte a Página.
- **Erro 10 ou 200 (permissão):** a Página ou o app não tem a permissão de publicação. Pode exigir revisão da Meta.
- **Limite de chamadas (códigos 4, 17, 32 e 613):** a Meta limitou as chamadas. O app tenta de novo depois.
- **Agendamento recusado:** o horário está fora do intervalo permitido. Escolha um horário mais próximo ou mais distante, dentro do intervalo.

## X (Twitter)

**Decisão: pendente (F5-T08, Etapa final).** Até a decisão, o adaptador do X **não está ativo**: o app não tem publicador para o X, a matriz de distribuição o marca como bloqueado e a tela Publicações mostra "X indisponível". Nenhuma publicação no X é enviada.

**Roteiro do spike (o usuário responde, com data e link em cada resposta):**
1. Existe plano **gratuito** que permita criar post **com vídeo** hoje? Qual o limite mensal?
2. Se for pago ou por uso: qual o custo por post e por upload de mídia? Cabe no orçamento zero do projeto?
3. O upload de vídeo exige **OAuth 1.0a** ou aceita **OAuth 2.0 com PKCE** (escopos tweet.write, media.write, users.read e offline.access)?
4. O console aceita o `redirect_uri` HTTPS do relay (F5-T03)?
5. Qual o tamanho e a duração máximos do vídeo e de cada parte do upload fragmentado?

**Fontes de partida (não decidem nada):** a documentação de upload fragmentado em [docs.x.com](https://docs.x.com/x-api/media/quickstart/media-upload-chunked). A pesquisa de 17/11/2026 apontou, em fontes secundárias, que o tier gratuito para novos desenvolvedores acabou e que o X passou a cobrar por uso. Isso é incerto até a página oficial de preços ser conferida.

**Como reabrir a decisão.** Quando as cinco respostas estiverem registradas e a decisão for "Implementar", o adaptador é ativado (F5-T09). Se a decisão for "Não implementar", o X continua desativado e a seção ganha a data e o motivo.

## Como o app inicia a conexão (TikTok, Instagram e Facebook)

Implementado **só com testes simulados**: nenhuma rede real foi chamada. O X segue de fora (F5-T08).

1. **Configure o relay.** Defina `AUTOCHANNEL_OAUTH_RELAY_URL` com a raiz HTTPS do site do relay (ex.: `https://<usuário>.github.io/<repo>`). O `redirect_uri` registrado no console de cada rede é `<raiz>/oauth/<rede>/` (`tiktok`, `instagram` ou `facebook`), exato e com a barra final. Sem a variável (ou com `http://`), o início responde 409 `oauth.relay_not_configured`.
2. **Cadastre o app da rede** em Configurações, em Credenciais: `tiktok_app` (`client_key` e `client_secret`) ou `meta_app` (`app_id` e `app_secret`). Sem ele, o início responde 409.
3. **Início:** `POST /api/v1/projects/{id}/oauth/{rede}/start` devolve `authorize_url` e `expires_in_s` (10 minutos). O Instagram exige o corpo `{"login_type": "facebook_login_for_business"}` ou `{"login_type": "business_login_for_instagram"}` (a escolha do spike F5-T05). O `state` é `<porta>.<nonce de 256 bits>`, de uso único.
4. **Retorno:** a rede volta ao relay, que repassa `code` e `state` ao app (`/api/v1/oauth/{rede}/callback`). O app troca o código, guarda o segredo cifrado no cofre e cria ou reativa a conta. **Exceção, o Facebook (F5-T33):** o retorno não cria conta; ele guarda as Páginas devolvidas (com o token de cada uma) cifradas no cofre, como segredo pendente do projeto (provedor `facebook_pending_pages`, validade de 10 minutos dentro do payload, uma pendência por projeto), e o usuário escolhe a Página no app (próximo item).
4a. **Escolha da Página (Facebook):** `GET /api/v1/projects/{id}/oauth/facebook/pending-pages` devolve `{pages: [{page_id, name}], expires_at}` (nunca o token); `POST …/oauth/facebook/select-page` com `{"page_id": "…"}` cria ou reativa só a conta daquela Página e apaga a pendência (com os tokens das outras); `POST …/oauth/facebook/cancel-selection` apaga a pendência (idempotente). Sem pendência ou expirada: 409 `oauth.no_pending_selection`; `page_id` fora da lista: 422 `oauth.page_not_pending`.
5. **Desconexão:** `POST /api/v1/projects/{id}/oauth/{rede}/actions/disconnect` apaga o segredo e marca a conta como `disconnected`. **Não revoga no lado da rede** (nenhum endpoint de revogação foi verificado; F5-T26).

**O que cada rede guarda no cofre.** TikTok: o refresh token (o access token é renovado a cada publicação). Instagram: JSON com o token de longa duração e a validade; a conta guarda o `login_type`. Facebook: JSON com o token da Página, sem validade.

**Escolha de Páginas e perfis.** No **Facebook**, o app lista as Páginas que a Meta devolver e conecta **só a que o usuário escolher** (F5-T33). No **Instagram** (login pelo Facebook), o app ainda conecta **todos** os perfis profissionais ligados às Páginas devolvidas; desconecte os que não quiser. **SPIKE (F5-T26):** confirmar que o diálogo da Meta restringe a lista às Páginas escolhidas pelo usuário.

**Não verificado (marcado `TODO(F5-T26)` no código):** o endpoint de troca do código do Business Login for Instagram (`api.instagram.com/oauth/access_token`), o formato da resposta dele, o campo `instagram_business_account` de `/me/accounts`, o nome do perfil do TikTok (a conta aparece como "Conta TikTok") e a revogação remota.

## Quadro-resumo

| Plataforma | Upload | Agendamento nativo | Exige auditoria ou revisão | Cota diária (teto do app) | Formato aceito |
|---|---|---|---|---|---|
| YouTube | arquivo direto | sim | auditoria da API (ver acima) | 10.000 unidades | vídeo longo 16:9 e Shorts 9:16 |
| TikTok | em partes (`FILE_UPLOAD`) | não (o app publica no horário) | auditoria do app; sem ela, posts ficam privados | 15 por dia | vídeo 9:16 |
| Instagram | resumable (Meta) | não (o app publica no horário) | revisão da Meta para publicar com contas que não são de testador | 25 em 24 h | Reel 9:16 |
| Facebook | em fases (Meta) | sim (a Meta publica no horário) | revisão da Meta, a confirmar (SPIKE) | 10 por dia (SPIKE) | Reel 9:16 |
| X | desativado | decisão pendente (F5-T08) | decisão pendente | não definida | decisão pendente |

## Erro, causa e ação

| Erro que a tela mostra | Causa provável | Ação |
|---|---|---|
| TikTok: publicação privada | o app ainda não tem auditoria do TikTok | solicite a auditoria; até lá, mantenha o aviso |
| TikTok: `upload_url` expirado (403) | o envio demorou mais do que a validade | o app refaz o envio uma vez; se repetir, publique de novo |
| TikTok: tarefa inexistente (404) | a tarefa de upload não existe mais | publique de novo |
| Instagram: token expirado | o token de longa duração venceu ou foi revogado | reconecte o Instagram |
| Instagram: permissão faltando | o app ainda não passou na revisão da Meta | aguarde a revisão ou use uma conta de testador |
| Facebook: token da Página expirado (190) | a Página foi removida da lista ou o token foi revogado | reconecte a Página |
| Facebook: permissão faltando (10 ou 200) | falta permissão de publicação na Página | confira as permissões do app e a revisão |
| Qualquer rede: cota esgotada | o limite diário ou de 24 h da conta foi atingido | o app reagenda sozinho para o próximo horário liberado |
| Qualquer rede: "agendamento perdido" | o horário original passou antes de a cota liberar | escolha um novo horário na tela Publicações |
| X: "X indisponível" | adaptador desativado até a decisão do spike | nenhuma; aguarde a decisão (F5-T08) |

## Pendências que dependem de conexão externa (Etapa final)

Tudo abaixo só pode ser fechado com acesso à documentação oficial das redes ou com contas reais. O código já tem testes com serviços simulados e deixa `TODO(F5-T26)` onde assume um valor não verificado. A lista completa, por tarefa, está em "Ações do usuário na Fase 5" no plano de desenvolvimento.

| O que falta | Tarefa | Situação |
|---|---|---|
| Cotas por rede: TikTok 15 por dia e 6 requisições por minuto no `init`, Instagram 25 em 24 h, Facebook 10 por dia | F5-T26 | **Não verificado.** Os limites do código são conservadores. |
| Limites de duração, tamanho e legenda; partes do upload do TikTok (5 a 64 MB, 1 a 1000) | F5-T26 | **Não verificado.** |
| Versão vigente da Graph API (hoje `v21.0`) e o significado do código de erro 200 da Meta | F5-T26 | **Não verificado.** A `v21.0` pode estar fora de suporte. |
| Escopos mínimos de cada rede (por exemplo, `pages_read_engagement` do Facebook) | F5-T26 | **Não verificado.** |
| Campos nativos de divulgação de conteúdo gerado por IA (TikTok e Meta) | F5-T26 | **Não verificado.** Hoje o aviso vai só como texto no fim da legenda. |
| Formato do `code_challenge` do TikTok e se a Meta aceita PKCE | F5-T26 | **Não verificado.** O ADR-013 marca "Incerto". |
| Pergunta para comentários no texto do Instagram: aceitável pela política da Meta? | F5-T26 | **Não verificado.** |
| `media_id` do Instagram quando a resposta de `media_publish` se perde; efeito de repetir o `finish` do Facebook; campo do link no status do TikTok | F5-T26 | **Não verificado.** |
| `creator_info`, privacidade por publicação e `audited` na API do TikTok | F5-T23 | **Não feita.** Depende da F5-T26; os três passos saem juntos. |
| Regras de redirect de TikTok, Meta e X, e conexão das contas | F5-T03, F5-T08 | **Não feita.** As rotas de início do OAuth ainda não existem; o relay responde 409. |

Para liberar a verificação (F5-T26), a rede da sessão do agente precisa abrir `developers.tiktok.com`, `developers.facebook.com` e `docs.x.com`, ou você mesmo confere as páginas e registra a data e o link de cada resposta.
