---
id: backup
title: Backup e restauração
route: /settings/backup
order: 52
---

# Backup e restauração

Em **Configurações › Backup** você cria cópias da sua instalação e, no aplicativo desktop, restaura uma delas.

## Criar um backup

1. Escolha o que incluir:
   - **Essencial** (padrão): o banco de dados e os arquivos que não dá para gerar de novo, como vídeos finais, miniaturas, áudios e músicas. Segmentos de vídeo e pôsteres ficam de fora, porque o app os gera de novo.
   - **Completo**: todo o armazenamento, inclusive os segmentos de vídeo. Ocupa mais espaço e demora mais.
2. Clique em **Criar backup agora**. O backup roda em segundo plano; quando termina, a tela avisa **Backup concluído** e o arquivo aparece na lista.

As cópias ficam na pasta `backups/`, ao lado da pasta de dados, em arquivos `.zip` com a data e a hora no nome. O app guarda os **5 mais recentes de cada tipo** (Essencial e Completo) e apaga os mais antigos.

Se algo falhar, a tela mostra o motivo e o que fazer. Se o backup demorar mais de dois minutos, a tela avisa e para de esperar; veja o log em **Configurações › Sobre**.

## Restaurar de um arquivo

A restauração só existe no **aplicativo desktop**. No navegador o botão fica desativado.

1. Clique em **Restaurar de um arquivo…** e leia o aviso.
2. Clique em **Continuar** e digite **RESTAURAR** para confirmar.
3. Escolha o arquivo `.zip`. O app confere o arquivo, troca os dados e reinicia.

O que acontece:

- **Seus dados atuais não são apagados.** Eles ficam numa pasta `antes-da-restauracao`, com a data e a hora, ao lado da pasta de dados. Se algo der errado, é só trazê-los de volta.
- Se o arquivo estiver corrompido, for de uma versão mais nova do app ou não couber no disco, a restauração é **recusada** e nada muda.
- **Tarefas que estavam na fila** no momento do backup (renders, uploads, outros backups) são **canceladas** ao restaurar, para não rodarem de novo sozinhas. Se uma publicação estava agendada, confira a agenda depois de restaurar.
- **Credenciais só funcionam no mesmo usuário e no mesmo computador do Windows.** As chaves ficam protegidas pelo Windows e não vão dentro do backup. Em outro computador ou outro usuário, você precisa digitar as chaves e reconectar as contas de novo.

## Guarde seus backups com cuidado

- **O `.zip` não é criptografado.** Ele contém o conteúdo dos seus projetos e dados de configuração. Guarde-o em um lugar seguro e não o compartilhe.
- O arquivo traz uma lista com a soma de verificação de cada item. Isso detecta **corrupção** (um arquivo cortado ou danificado), mas **não** protege contra alguém que altere o arquivo de propósito. Restaure apenas backups que você mesmo criou ou que vieram de uma fonte em que você confia.
- Copie os backups para outro disco ou para a nuvem de vez em quando. Uma cópia na mesma pasta não protege contra a perda do computador.
