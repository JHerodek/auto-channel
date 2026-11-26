# Agente de render (PC do usuário)

> Guia do agente de render da F6 (perfil `hybrid`, ADR-006 e ADR-011). O agente é opcional: sem ele, o painel online renderiza no próprio servidor ou no Lambda.

## O que é

O **agente** é um processo que roda no seu PC e faz trabalho de render pesado (`render.segment`) para o painel online. Ele só faz **conexões de saída HTTPS** para o domínio do painel: nenhuma porta do PC fica aberta. Não recebe nenhum segredo de nuvem (AWS): só o próprio token e a própria chave de assinatura.

O agente não usa a GPU hoje: renderiza com `libx264` no processador, o mesmo resultado em qualquer máquina.

## 1. Criar o agente

1. No painel online, abra **Fila** e vá à aba de **agentes**.
2. Clique em **Novo agente** e dê um nome curto (ex.: `pc-da-sala`).
3. O painel mostra **uma única vez** o **token** (começa com `acag_`) e a **chave de assinatura** (base64). Copie os dois agora: depois disso o painel não os mostra de novo.

Se perder os dois, revogue o agente e crie outro (passo 4).

## 2. Guardar o token e a chave

Guarde cada segredo em um arquivo de texto, só com o valor, numa pasta que só o seu usuário lê:

- `agent.token`: o token inteiro, uma linha;
- `agent.key`: a chave de assinatura, uma linha.

No Windows, guarde em `%APPDATA%\Auto-Channel\agente\` (a pasta já é privada do seu usuário). No Linux, use `chmod 600` nos dois arquivos.

Nunca cole o token ou a chave em linha de comando, em e-mail ou em conversas: quem vê a lista de processos ou o histórico do terminal vê o segredo.

## 3. Rodar o agente

O comando lê os segredos **de arquivos**:

```bash
autochannel agent run \
  --url https://painel.exemplo.com \
  --token-file /caminho/agent.token \
  --signing-key-file /caminho/agent.key
```

- A URL precisa ser `https://`. Só `127.0.0.1` e `localhost` aceitam `http://` (desenvolvimento).
- Código de saída `2`: configuração inválida (o erro mostra o arquivo que faltou). Não conecta.
- Código de saída `3`: o painel recusou o token (agente revogado ou inválido). Gere outro agente.
- Erro de rede: o agente espera (1 s, 2 s, 4 s… até 1 min) e tenta de novo sozinho.

### Como serviço

**Linux (systemd)**: crie `/etc/systemd/system/autochannel-agent.service`:

```ini
[Unit]
Description=Auto-Channel: agente de render
After=network-online.target
Wants=network-online.target

[Service]
User=seu-usuario
ExecStart=/opt/autochannel/venv/bin/autochannel agent run --url https://painel.exemplo.com --token-file /home/seu-usuario/.config/autochannel/agent.token --signing-key-file /home/seu-usuario/.config/autochannel/agent.key
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Depois: `sudo systemctl enable --now autochannel-agent`.

**Windows, pelo próprio app (recomendado)**: em **Configurações › Sistema › Modo agente**, marque **Ligar o modo agente**, informe o endereço do painel, cole o token e a chave e clique em **Salvar**. O token e a chave ficam cifrados pelo sistema (DPAPI do seu usuário) e não voltam a aparecer na tela. O agente sobe junto com o app e o menu da bandeja mostra o estado ("Agente: ativo", "Agente: parado" ou "Agente: falhou").

**Windows, como serviço próprio**: use uma **Tarefa Agendada** que roda `autochannel agent run ...` ao entrar no Windows (ação "Iniciar um programa", com os mesmos argumentos). Não rode os dois ao mesmo tempo para o mesmo agente.

## 4. Revogar

Para desligar um agente (perdeu o PC, trocou de máquina, suspeita de vazamento):

1. Na aba de agentes da Fila, clique em **Revogar** no agente.
2. Pare o processo no PC (`systemctl stop` ou encerre a tarefa agendada).
3. Apague os arquivos `agent.token` e `agent.key` (ou, no app, cole um token novo e salve: o antigo é substituído).

Um agente revogado para de receber trabalho na hora, e o token dele deixa de funcionar mesmo que alguém tenha a cópia.

## Limitações (estado atual)

- O agente não usa GPU.
- Enquanto o agente estiver offline, os segmentos de render ficam na fila e o servidor pode renderizá-los no próprio painel (`RENDER_BACKENDS`).
- Produzir um vídeo inteiro com o PC desligado é lento: só o render dos segmentos sai do servidor, e o alinhamento, o áudio mestre e a montagem continuam nele.

## Ação do usuário

Para o primeiro uso no painel online (domínio, IP elástico e configuração inicial da senha) siga o `infra/aws/README.md`. O executor não acessa o servidor.
