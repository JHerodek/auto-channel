# Políticas de conteúdo: regras de guardrail (F1-T07)

Última atualização: 2026-11-18.

Estas regras são uma triagem automática por palavras e padrões, aplicada ao texto do roteiro antes
da aprovação. Elas **não** substituem a revisão humana nem a análise das políticas das plataformas.
A revisão de conformidade pelo agente `platform-compliance` está **pendente**.

## Pacote do nicho saúde e bem-estar

Ativado quando o nicho do projeto contém "saúde", "nutrição" ou "bem-estar" (sem acento).

| Regra | Severidade | Efeito |
|---|---|---|
| `cure_claim` | blocking | Bloqueia a aprovação: alegação de cura |
| `guarantee_claim` | blocking | Bloqueia a aprovação: garantia de resultado |
| `replace_treatment` | blocking | Bloqueia a aprovação: sugere substituir tratamento ou médico |
| `diagnosis` | warning | Só aparece no relatório: diagnóstico do espectador |
| `crisis_terms` | blocking, ou warning se houver canal de apoio (ex.: CVV 188) | Menção a suicídio, automutilação |
| `missing_disclaimer` | blocking | Roteiro sem aviso de que não substitui profissional |

Outros nichos não têm regras fixas nesta versão.

## Regra de aprovação

- Relatório `blocking`: aprovar retorna 409 `guardrails.blocking`, com os trechos indicados.
- Relatório ainda não gerado (roteiro recém-editado): aprovar retorna 409 `guardrails.pending`.
- Relatório `warning` ou `none`: a aprovação é permitida.

Os padrões estão em `backend/src/autochannel/pipeline/guardrails.py`.

## Atribuições de stock (F1-T13)

Clipes baixados do Pexels entram com `attribution_required=true` e o autor e a página de origem
ficam em `assets.source`. A descrição do vídeo deve citar essas atribuições (recomendação do
Pexels; a inclusão automática na descrição é a F1-T22). Licença: "Pexels License".

## Checagens mínimas antes do upload (F1-T22)

Verificação de dados: 2026-11-18. A conferência das políticas atuais do YouTube (conteúdo
sintético, público infantil) pelo agente `platform-compliance` **ainda não foi feita**.

| Código | Bloqueia quando |
|---|---|
| `synthetic_disclosure` | há imagem ou vídeo de IA e o conteúdo sintético não foi declarado |
| `made_for_kids` | o usuário não respondeu se o vídeo é para crianças |
| `disclaimer` | o nicho exige aviso e ele não está na descrição |
| `stock_attribution` | há clipes que exigem crédito e o crédito não está na descrição |
| `guardrails` | o relatório do roteiro é bloqueante |
| `seo_limits` | os metadados passam dos limites do YouTube |

Agendar e exportar retornam 409 `compliance.blocking` enquanto houver algum item de bloqueio.
A voz sintética gera só um aviso (`WARN`) enquanto não for confirmada.


## Limites por plataforma (F5-T02 e F5-T10)

Os valores abaixo estão no código (`pipeline/seo_rules.py`, `publishers/quota.py`). Eles são **conservadores** e foram definidos em **24/11/2026** sem conferência na página oficial nesta execução. Status: **pendente de verificação**. Antes de publicar qualquer um deles como fato, reconfirme na página oficial e troque "pendente" pela data e pelo link.

| Plataforma | Legenda | Hashtags | Cota por conta (publicações) | Janela | Verificado em |
|---|---|---|---|---|---|
| YouTube | título ≤ 100; descrição ≤ 5000 bytes; tags ≤ 500 | ≤ 3 | 10.000 unidades/dia (já existia) | dia do fuso do Pacífico | conferido na F1 |
| TikTok | legenda ≤ 2200 caracteres | ≤ 10 | 15 | dia (UTC) | pendente |
| Instagram | legenda ≤ 2200 caracteres | ≤ 30 | 25 | janela móvel de 24 h | pendente |
| Facebook | legenda ≤ 5000 caracteres | ≤ 10 | 10 | dia (UTC) | pendente |
| X | texto ≤ 280 caracteres | ≤ 3 | sem regra: adaptador desativado até a decisão do spike F5-T08 | — | pendente (F5-T08) |

Notas:
- A cota de TikTok, Instagram e Facebook é contada pelas publicações da própria conta (`publications` em envio ou enviadas). O YouTube segue a cota por cliente OAuth em `usage_records`.
- A janela móvel usa a data de atualização da publicação, porque `usage_records` guarda só o dia.

## Programa de Parcerias do YouTube (F4-T07)

Limites usados no estágio do YPP (`backend/src/autochannel/pipeline/strategy/monetization.py`, `YppThresholds`): 1.000 inscritos e 4.000 horas de exibição pública em 12 meses, ou 10 milhões de visualizações de Shorts em 90 dias. Valores vindos da ficha F4-T07.

Status: **conferência na página oficial pendente**. A tentativa de acesso a `support.google.com` falhou por bloqueio de rede da sessão (domínio fora da lista permitida), em 2026-11-24. Até a conferência, a UI mostra os limites como estimativa. Revisão do agente `platform-compliance` também pendente.
## Fontes adicionais da F3 (registradas em 24/11/2026)

Status: **pendente de verificação** nas páginas oficiais. Esta seção foi escrita a partir do código e das fichas; a conferência do `platform-compliance` ainda não foi feita.

- **Pixabay (vídeos e imagens de stock):** licença "Pixabay Content License". Atribuição **não** obrigatória (`attribution_required=false`). A chave vai na query da URL. **Ainda não há máscara da URL nos logs** (pendente: o platform-compliance e a correção de código precisam tratar isso antes de publicar). **Conferido na documentação oficial da API (25/11/2026):** limite de 100 requisições por 60 s por chave (`pixabay:default`); `q` com no máximo 100 caracteres; as requisições **devem ficar em cache por 24 h** (`CachedStockProvider`); a miniatura vem de `videos.<tamanho>.thumbnail` (`picture_id` não consta na resposta de vídeos); as URLs devolvidas servem só para exibir resultados temporariamente, e o clipe escolhido é baixado para o storage do projeto; a API pede mostrar a origem dos vídeos sempre que exibir resultados de busca.
- **Veo (vídeo por IA, pago):** conteúdo gerado por IA deve ser declarado como sintético antes da publicação. O sistema marca essas cenas com o selo "Conteúdo sintético (IA)" e a checagem `synthetic_disclosure` pede a declaração. Modelo, preço por segundo, resolução e prazo de retenção do arquivo no servidor do Google **não foram conferidos**; o preço do código é uma estimativa editável, e o prazo de retenção do arquivo no servidor são **não verificados**; o código baixa o arquivo logo após a geração, sem confirmação oficial desse prazo.
- **ComfyUI (vídeo por IA local):** roda na máquina do usuário; não há envio de conteúdo a terceiros. Os workflows são versionados em `providers/video/workflows/` e não são editados in loco.
