---
id: configuracoes
title: Configurações globais
route: /settings
order: 50
---

# Configurações globais

Estas preferências valem para todos os projetos:

- **Provedores.** Chaves de cada serviço (Gemini, OpenAI compatível, Pexels). Cada chave aparece só com os últimos quatro caracteres. **Testar conexão** verifica a chave quando o provedor já tem teste disponível.
- **Modelos, vozes, renderização e armazenamento.** Formulários com os valores padrão. Um erro de validação aparece junto ao campo que precisa de correção.
- **Limites e reservas de IA.** Em **Modelos**, os limites locais padrão do Gemini são conservadores (5 requisições por minuto e 100 por dia); o Google não publica números fixos do Free Tier, então confira o seu limite real no AI Studio e ajuste. Esses dois limites são seus: aceitam números inteiros de 1 em diante e, **deixando o campo vazio, o app não aplica limite local** (o Google ainda pode recusar). Quando o limite local estourar, o app **não espera** o minuto ou o dia virar: se houver uma reserva ligada, o pedido vai direto para ela, respeitando o limite da própria reserva (no OVH anônimo, 2 por minuto); se nenhuma reserva estiver livre, o pedido espera na fila como antes. Quando o Gemini recusar por cota (erro 429) ou ficar indisponível, o app usa as reservas, nesta ordem: a sua própria (URL, modelo e chave OpenAI compatível), o OVHcloud AI Endpoints (ligado por padrão; sem chave o acesso é anônimo e limitado a 2 requisições por minuto por IP e por modelo) e o Kilo Gateway (desligado por padrão e sem modelo definido). No Kilo, a documentação oficial permite acesso sem chave **somente a modelos gratuitos** (ID terminado em `:free`, lista em kilo.ai/models, que muda), com limite de 200 requisições por hora por IP; qualquer outro modelo exige chave. **Atenção (privacidade):** ao usar uma reserva, seja por limite local, por cota ou por indisponibilidade, o texto do pedido (roteiro, tema e dados do canal incluídos no prompt) é enviado ao OVHcloud, ao Kilo ou ao serviço que você informou. Segundo as condições do OVHcloud (Anexo 10, AI Endpoints), os modelos rodam em datacenters da União Europeia, o conteúdo não é guardado nem usado para treinar modelos, mas o OVH registra metadados técnicos de cada chamada; essas condições são escritas para clientes com conta e não tratam do uso anônimo. No Kilo, o serviço é operado nos EUA e, segundo a documentação, o pedido é repassado a provedores terceiros: os modelos gratuitos (por exemplo o Auto Free) podem usar provedores que registram prompts e respostas e as usam para melhorar seus serviços, por isso a própria documentação pede para não enviar dados pessoais ou confidenciais. Se não quer isso, desligue as reservas. Sobre o Gemini no plano gratuito, a página de preços do Google indica que o conteúdo é usado para melhorar os produtos deles.
- **Aparência.** Claro, escuro ou sistema.
- **Segurança.** Liga e desliga o login opcional, troca a senha, define o tempo de inatividade até o bloqueio (de 5 a 480 minutos) e gera um novo código de recuperação. A senha precisa ter pelo menos 8 caracteres. Trocar a senha encerra as outras sessões abertas. O código é mostrado uma única vez; confirme que o guardou antes de fechar a tela. Desligar o login e gerar um novo código pedem a senha atual.

Alterações são salvas quando você clica em **Salvar**, e a mensagem "Salvo" confirma. Se algo falhar, a tela diz o motivo.

## Valores padrão e valores seus

O formulário só grava o que você mudou. Os campos que ainda seguem o padrão do sistema continuam seguindo: se uma versão futura mudar o padrão, ele vale para você também. Para um campo que você já tinha mudado, **Restaurar padrão** o devolve ao padrão do sistema na hora de salvar.
