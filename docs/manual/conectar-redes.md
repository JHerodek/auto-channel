---
id: conectar-redes
title: Conectar redes sociais
route: /p/:slug/settings/accounts
order: 31
---

# Conectar redes sociais

Para publicar em uma rede, você conecta a sua conta dela ao projeto. A conexão é feita pelo próprio navegador: você entra na sua conta, autoriza o app e volta para o Auto-Channel.

## Como conectar pelo app

Em **Configurações do Projeto › Contas conectadas** há um cartão para o **YouTube**, o **TikTok**, o **Instagram** e o **Facebook**. Cada cartão mostra o estado da conta com texto e ícone: **Conectada**, **Desconectada**, **Expirando**, **Revogada**, **Com erro** ou **Conectando…**.

Para conectar o TikTok, o Instagram ou o Facebook:

1. No cartão da rede, use **Conectar o TikTok** (ou **Conectar o Instagram**, **Conectar o Facebook**). No Instagram, escolha antes o **tipo de login**: **Entrar com o Instagram** (login do Instagram da conta profissional) ou **Entrar com o Facebook** (a conta do Instagram precisa estar ligada a uma Página). Sem escolher, o app não inicia a conexão.
2. O app abre a página de autorização da rede em **uma nova aba do navegador**. O app só abre endereços https da própria rede; se receber outro, recusa e avisa.
3. No navegador, entre na sua conta, confira o que o app pede e autorize. Depois volte ao Auto-Channel.
4. A tela confere sozinha o estado da conta (o cartão mostra **Conectando…**). Quando a conta for conectada, o estado muda para **Conectada**. Se a conexão não terminar em 5 minutos, aparece um aviso e **Tentar de novo**; **Cancelar** interrompe a espera.

**Facebook: escolha a Página.** Depois de autorizar, o cartão do Facebook mostra a lista das Páginas que a Meta liberou. Marque **uma** e use **Conectar esta Página**: só ela vira conta do projeto, e o app descarta o acesso às outras. **Cancelar** descarta a lista sem conectar nada. A escolha vale por 10 minutos; se aparecer **A escolha expirou; conecte de novo**, use **Conectar o Facebook** outra vez.

O app nunca mostra senhas, chaves nem tokens: só o estado da conta. Se a conta estiver **Expirando**, **Revogada** ou **Com erro**, o cartão oferece **Reconectar**.

Se aparecer o aviso de que **falta configurar o relay do OAuth**, a conexão não pode começar: veja a seção abaixo. Se aparecer que as **credenciais do app** da rede não foram cadastradas, use o link **Ir para as credenciais**.

O **YouTube** é conectado do mesmo jeito, pelo botão **Conectar o YouTube**.

## O que ainda não está pronto

A tela e o envio existem e foram testados com serviços simulados, mas **a conexão com contas reais do TikTok, do Instagram e do Facebook ainda não foi testada**. Ela depende de duas coisas que ficam para a **Etapa final** do projeto:

- **Registrar o app em cada rede** (TikTok for Developers e Meta for Developers) e cadastrar as credenciais do app no Auto-Channel.
- **Configurar o relay do OAuth**: o endereço HTTPS público que recebe a volta da autorização das redes e a entrega ao app no seu computador.

Até lá, esperar que o app avise que falta o relay ou as credenciais é o comportamento correto, e nada é publicado nessas redes.

O X ainda não tem previsão: a decisão depende de verificar o plano de uso da API do X.

## O que você precisa ter, por rede

**TikTok.** Uma conta do TikTok. Sem a auditoria do app pelo TikTok, **todo post sai privado** (só você vê). A tela mostra esse aviso.

**Instagram.** Uma conta do Instagram **profissional** (Business ou Creator), ligada a uma Página do Facebook. A Meta pode exigir revisão do app para publicar em contas que não são de testador.

**Facebook.** Uma Página do Facebook que você administra. Você precisa de permissão para publicar nela. O acesso e a eventual revisão do app dependem da Meta.

## Como desconectar e revogar o acesso

Para desconectar uma rede, use **Desconectar o …** no cartão dela (por exemplo **Desconectar o TikTok**). O app pede confirmação e então apaga o acesso guardado no seu computador; o cartão volta para **Desconectada**. No TikTok, no Instagram e no Facebook o app **ainda não revoga o acesso do lado da rede**: para isso, entre nas configurações de segurança da conta e remova o Auto-Channel da lista de apps conectados. No YouTube, o app também revoga o acesso no Google ao desconectar.

Revogar não apaga os vídeos que já foram publicados. Os agendamentos que estavam na própria rede podem continuar valendo. Se preferir, cancele-os antes, pela tela Publicações ou pelo painel da rede.

Quem quer os detalhes técnicos (escopos, limites e erros) encontra tudo no [guia de conexão das plataformas](../guias/conectar-plataformas.md).
