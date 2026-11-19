# Segredos no desktop

> Modelo da KEK (F2-T05). Complementa a ARQUITETURA §6 (Credenciais).

## Modelo

- **KEK** (chave de criptografia de credenciais): 32 bytes aleatórios, criados na primeira execução do app. Com ela o backend cifra as credenciais (AES-256-GCM em envelope, F0-T11).
- A KEK **nunca fica em texto puro**. Ela é guardada em `kek.bin`, cifrada pelo `safeStorage` do Electron. No Windows, isso é a **DPAPI do usuário**: só o mesmo usuário do Windows, na mesma máquina, consegue decifrar.
- Onde fica: `%APPDATA%\Auto-Channel\kek.bin`.
- A cada início, o processo principal lê a KEK, registra o valor como segredo do log (redigido) e a entrega ao backend pela variável `APP_MASTER_KEY`, montada pela lista de permissão de `buildEnv` (`desktop/src/main/sidecar/env.ts`).
- Se o cofre do sistema não estiver disponível, o backend **não sobe** e a tela de erro explica o motivo. Nenhuma chave substituta é inventada.

## Regras de implementação

- A escrita de `kek.bin` é atômica (arquivo `.tmp` e troca por `rename`).
- Um `kek.bin` que não pode ser decifrado **nunca é sobrescrito**: sobrescrever faria perder todas as credenciais.
- Se o sistema rotacionar a chave de cifragem (`shouldReEncrypt`), o blob é regravado com a chave nova; a KEK continua a mesma.

## O que acontece ao mover a pasta de dados

- Copiar só a pasta `data` (ou um backup `.zip` sem `kek.bin`) para **outro PC ou outro usuário** não basta: o `kek.bin` não decifra lá. As credenciais cifradas ficam inúteis e precisam ser **digitadas de novo** nas Configurações.
- O backup (F2-T08) deve tratar isso: o `kek.bin` é necessário para restaurar as credenciais no mesmo usuário e máquina. A decisão final fica para a F2-T08.

## Limites conhecidos

- Quem tem acesso à sessão do usuário do Windows pode usar o app e, portanto, as credenciais. Isso é o modelo de usuário único (ADR-012).
- Login opcional do app (ADR-012) não protege a KEK: ela é protegida pelo sistema, não pela senha do app.
