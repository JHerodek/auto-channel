# Plano: YouTube - Alimentação e Saúde Mental

## 1. Preparação (Semana 1)

### 1.1. Definir nicho específico
- Opção A: Receitas para saúde mental (comida funcional)
- Opção B: Mitos sobre nutrição e saúde mental
- Opção C: Alimentação para ansiedade e estresse
- Opção D: Intestino-mente (gut-brain axis)

**Recomendado:** Começar com Opção D (intestino-mente) - alto interesse, pouco concorrência direta.

### 1.2. Criar conta do YouTube
- Usar email profissional (não pessoal)
- Nome do canal: "Nome + Nicho" (ex: "NutriçãoMente" ou "Mente Saudável")
- Criar logo simples (Canva) e banner
- **Sugestões de logo:** cérebro estilizado + talher, cores verdes/azuis (calma + saúde), tipografia sans‑serif limpa.
- **Banner:** tagline “Nutrição que cuida da sua mente”, fundo com foto de alimento colorido.

### 1.3. Definir plataforma de edição
- Opção A: CapCut (grátis, fácil)
- Opção B: DaVinci Resolve (profissional, curva de aprendizado)
- Opção C: Premiere Rush (intermediário)

**Recomendado:** CapCut para início - rápida, boa qualidade.

## 2. Conteúdo (Semana 2-4)

### 2.1. Criar 10 vídeos piloto
Foco: conteúdo educativo + prático

**Série 1: Conceitos Básicos (3 vídeos)**
1. "O que é gut-brain axis?"
2. "Como a inflamação afeta a mente?"
3. "Alimentos que melhoram o humor"

**Série 2: Receitas Funcionais (4 vídeos)**
4. "Smoothie para reduzir ansiedade"
5. "Prato anti-inflamatório em 15 min"
6. "Snack para picos de estresse"
7. "Jantar para sono melhor"

**Série 3: Mitos (3 vídeos)**
8. "Você precisa deixar de comer tudo?"
9. "Suplementos para saúde mental são necessários?"
10. "Dieta cetogênica é boa para depressão?"

### 2.2. Estrutura padrão dos vídeos (90-120s)
- **0-5s**: Gancho (pergunta ou problema)
- **5-30s**: Resumo do que será abordado
- **30-90s**: Conteúdo principal (conteúdo, receita, mito)
- **90-120s**: Chamada para ação (inscrever-se, comentar)

### 2.3. SEO (Otimização)
- Título: "Como X + benefício + resultado"
- Descrição: 150-200 palavras com palavras-chave
- Tags: 5-10 palavras-chave principais
- Thumbnail: Texto grande, contraste, expressão facial

### 2.4. Automação com IA
- **Geração de vídeo:** usar Synthesia, Pictory ou Runway; enviar script (texto) via API → recebe MP4 pronto com avatar/narração.
- **Upload automático:** script PowerShell/Python que chama a YouTube Data API (videos.insert) usando credenciais OAuth; preenche título, descrição, tags e publica.
- **Respostas a comentários:** monitorar a YouTube Comments API (list); para novos comentários, gerar resposta com ChatGPT (prompt “Responder de forma curta e amigável ao tópico X”). Publicar via comments.insert.
- **Agendamento:** usar cron (Windows Task Scheduler) ou `cron_create` para rodar o script diariamente.

## 3. Publicação (Semana 5)

### 3.1. Frequência
- Início: 1 vídeo por semana
- Depois de 3 meses: 2 vídeos por semana

### 3.2. Horário de publicação
- Estudos: 12h-15h ou 18h-21h (horário de almoço/jantar)
- Testar e medir resposta

### 3.3. Plataformas secundárias
- Postar no YouTube Shorts (formato curto)
- Compartilhar em Instagram Reels/TikTok
- Compartilhar no Reddit (subreddits sobre saúde/ansiedade)

## 4. Crescimento (Semana 6-12)

### 4.1. Engajamento
- Responder TODOS os comentários
- Criar séries (sugere consistência)
- Pedir feedback (ex: "Qual receita você quer ver a seguir?")

### 4.2. Parcerias
- Convidar nutricionistas/psicólogos para entrevistas
- Colaborar com outros criadores de saúde mental

### 4.3. Tráfego pago (opcional)
- Google Ads (foco em "receitas para ansiedade", "comida boa para mente")
- Meta Ads (Instagram/Facebook)

## 5. Monetização (Quando atingir 1K inscritos)

### 5.1. YouTube Partner Program
- Aplicar quando atingir 1K inscritos e 4K horas
- Taxa: 55% dos anúncios vêm para você, 45% para o YouTube

### 5.2. Outras fontes de renda (antes de monetização)
- Afiliados: Amazon Associates (livros sobre nutrição, suplementos)
- Parcerias: marcas de alimentos saudáveis
- Assinatura: YouTube Premium (se tiver 1K inscritos)

## 6. Ferramentas Essenciais

### 6.1. Gravação
- Smartphone ou câmera 4K
- Microfone externo (importante para qualidade de áudio)

### 6.2. Edição
- CapCut (grátis)
- Canva (thumbnails)

### 6.3. SEO
- TubeBuddy ou VidIQ (extensões para Chrome)
- Google Trends (pesquisar tendências)

### 6.4. Analytics
- YouTube Studio (dados oficiais)
- Google Analytics (se tiver site/blog)

## 7. Métricas para acompanhar

### 7.1. Principais KPIs
- Taxa de retenção (você quer acima de 30%)
- Inscrições por vídeo
- Visualizações por vídeo
- CTR (cliques no thumbnail)

### 7.2. Testar e otimizar
- Se taxa de retenção baixa: melhorar gancho ou ritmo
- Se CTR baixo: testar diferentes thumbnails
- Se inscrições baixas: melhorar chamada para ação

## 8. Erros comuns a evitar

1. **Fazer vídeos muito longos** (pessoas não assistem)
2. **Não ter consistência** (publicar aleatoriamente)
3. **Esquecer otimização** (não colocar palavras-chave)
4. **Não responder comentários** (perde engajamento)
5. **Copiar tendências sem contexto** (não cria autoridade)

## 9. Cronograma de 3 meses

### Mês 1
- Semana 1: Preparação (conta, logo, ferramentas)
- Semana 2-4: Criar 10 vídeos piloto
- Semana 5: Publicar 3 vídeos (2 por semana)

### Mês 2
- Semana 6-8: Criar 4 vídeos (1 por semana)
- Semana 9: Criar 4 vídeos curtos (YouTube Shorts)
- Semana 10-12: Publicar 8 vídeos + engajar

### Mês 3
- Semana 13-16: Criar 8 vídeos
- Semana 17-20: Publicar + analisar métricas
- Semana 21-24: Ajustar estratégia, focar no que performou melhor

## 10. Primeira semana prática

1. **Dia 1-2**: Definir nicho, criar conta, criar logo (Canva)
2. **Dia 3-4**: Baixar CapCut, aprender 3 técnicas básicas
3. **Dia 5-7**: Gravar 3 vídeos pilotos (foco em qualidade, não quantidade)
4. **Dia 8-10**: Editar e publicar 1 vídeo
5. **Dia 11-14**: Planejar próximos 7 vídeos
