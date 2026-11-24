---
id: visao-geral
title: Visão geral
route: /
order: 20
---

# Visão geral

A tela inicial leva você ao seu projeto. No topo ficam três controles:

- **Projeto.** Seletor com todos os canais. Trocar de projeto mantém a seção em que você está.
- **Tema.** Claro, escuro ou sistema. A escolha é salva no seu perfil.
- **⏻.** Sessão e saída. Com o login opcional ligado, aparece **Encerrar sessão**. **Sair do Auto-Channel** fecha o app com segurança, depois de confirmação. Se o servidor não confirmar, a tela avisa e nada é encerrado de mentira. **Esc** fecha a lista.
- **?** Ajuda da tela atual (atalho **?** ou **F1**).

A barra lateral (ou a barra inferior, no celular) reúne as seções principais: Esteira, Ideias, Calendário, Fila e Configurações. Algumas seções ainda estão em construção e mostram uma mensagem de "Em breve".

## Indicadores, alertas e atividade

A tela inicial também mostra a situação da instalação inteira:

- **Custo do mês, cota do YouTube e disco.** Os três indicadores somam todos os canais. A cota do YouTube zera à meia-noite do fuso do Pacífico, que é quando a API libera de novo.
- **Alertas.** Cada alerta diz o que aconteceu e traz o botão que resolve. *Orçamento*: o gasto do mês passou do alerta configurado (**Ajustar orçamento**). *Cota esgotada*: as publicações foram adiadas (**Ver fila**). *Disco*: o uso chegou perto da cota (**Liberar espaço**). *Conexão revogada*: o YouTube recusou o acesso do canal (**Reconectar YouTube**). *Tarefas mortas*: alguma tarefa esgotou as tentativas nas últimas 24 horas (**Ver fila**).
- **Cartão de cada canal.** Mostra as aprovações pendentes, o gasto do mês e a receita estimada do mês. Clique no nome do canal para abrir a Esteira. O link **ver painel de receita** leva ao painel do canal (veja o capítulo Receita). A receita do mês é uma estimativa do YouTube somada à receita lançada à mão.
- **Atividade.** Lista as tarefas que terminaram (concluídas, com falha ou esgotadas) enquanto a tela está aberta. A lista atualiza sozinha, sem recarregar a página, e não guarda histórico: para o histórico completo, use a **Fila**.

## Login opcional

Por padrão, o Auto-Channel abre direto, sem senha, porque roda só no seu computador. Se quiser exigir senha, ligue o login em **Configurações › Segurança**. Ao ligar, o app mostra um **código de recuperação** uma única vez: guarde-o em lugar seguro. Com ele você desliga o login se esquecer a senha.

Depois de algum tempo sem uso (o padrão é 30 minutos, ajustável na mesma tela), a sessão encerra e o app pede a senha de novo. Errar a senha várias vezes seguidas faz o app esperar antes de aceitar nova tentativa.
