# Rota ESG · Entrevistas (Electron)

App desktop para as entrevistas da Rota ESG do Transportador. Dois perfis de uso:

- **Entrevistado**: escolhe o tipo (gestor/administrativo, técnico do Despoluir ou da federação, especialista) e responde ao roteiro. As perguntas aparecem agrupadas por bloco, e o bloco de controles traz uma ficha por área. Ao concluir, salva um arquivo `.json` da entrevista. Um rascunho fica salvo neste computador enquanto a pessoa preenche.
- **Entrevistador**: importa os arquivos `.json`, revisa cada resposta (evidência vista, efeito na hipótese, observação) e acompanha o **Painel**, com as abas **Registro**, **Inventário**, **Perguntas** e **Fica para depois**, espelhando a planilha original. Exporta tudo para **Excel** (`.xlsx`), com as fórmulas do Painel vivas.

Fluxo entre as duas pessoas: o entrevistado envia o `.json` (e-mail, pasta compartilhada, pendrive). O entrevistador importa no app. Não há servidor: cada computador tem seus próprios dados.

## Instalar (Windows)

Execute `Rota-ESG-Entrevistas-Setup-<versão>.exe`. O instalador não pede administrador: instala para o usuário atual em `%LOCALAPPDATA%\Programs\Rota ESG Entrevistas` e cria atalhos na área de trabalho e no menu Iniciar.

O instalador não é assinado digitalmente. Na primeira execução o Windows SmartScreen pode mostrar "O Windows protegeu o computador": clique em **Mais informações** e depois em **Executar assim mesmo**.

Para desinstalar, use "Aplicativos instalados" do Windows ou o atalho no menu Iniciar. As entrevistas importadas ficam preservadas em `%APPDATA%\rota-esg-entrevistas`; apague essa pasta manualmente se quiser removê-las.

## Rodar em desenvolvimento

```bash
npm install
npm start      # abre o app
npm test       # regras + geração da planilha (sem abrir a janela)
```

Os dados do entrevistador ficam em `entrevistas.json` na pasta de dados do app (Windows: `%APPDATA%\rota-esg-entrevistas`), a mesma no app instalado e em desenvolvimento.

## Gerar o instalador

```bash
npm run dist
```

Gera `dist/win-unpacked` com o electron-builder e compila `build/installer.nsi` com o `makensis` nativo (`scripts/build-installer.sh`). No Linux e no macOS não precisa de Wine. O executável usa o ícone padrão do Electron.

## Estrutura

- `src/main/` processo principal: diálogos de arquivo, armazenamento e geração do Excel (`excel.js`).
- `src/main/preload.js` expõe ao renderer apenas as funções necessárias.
- `src/renderer/` interface (HTML, CSS e JS sem framework).
- `src/shared/logic.js` regras compartilhadas: registro, inventário e Painel.
- `src/shared/seed.json` perguntas, áreas de controle, hipóteses e "Fica para depois", gerados da planilha original por `scripts/extract-seed.py`.

Para refazer o roteiro a partir de uma nova versão da planilha:

```bash
python3 scripts/extract-seed.py caminho/para/Perguntas_de_Entrevista.xlsx
```

## Limites conhecidos

- Não há login: "entrevistado" e "entrevistador" são modos de uso do app, não contas com senha. Quem tiver o app no computador consegue abrir o modo entrevistador.
- Sem sincronização em tempo real entre computadores; a troca é por arquivo `.json`.
- Não registre nomes de trabalhadores, diagnósticos, detalhes de acidentes nem dados de CAT (ver o roteiro).
