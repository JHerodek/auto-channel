---
description: Revisa as mudanças atuais (ou uma branch/arquivo) contra as regras do projeto
argument-hint: "[branch | caminho] (opcional)"
---

Revise as mudanças de: $ARGUMENTS (se vazio, use `git diff` + `git diff --staged` da branch atual contra a `main`).

1. Leia o diff completo e os arquivos tocados no contexto necessário.
2. Delegue em paralelo, conforme o que foi alterado:
   - sempre ao agente `code-reviewer`;
   - ao `security-auditor` se tocar em `api/`, `secrets/`, auth, credenciais, OAuth, agentes, upload ou execução de subprocess (FFmpeg);
   - ao `media-pipeline-expert` se tocar em `render/`, `pipeline/voice*`, legendas ou FFmpeg;
   - ao `platform-compliance` se tocar em `publishers/`, guardrails, prompts ou metadados de SEO;
   - ao `ui-reviewer` se tocar em `frontend/` ou `desktop/` (UI).
3. Verifique a DoD de `docs/PLANO-DESENVOLVIMENTO.md` §8: testes, cobertura de 80%, nenhuma API real em testes, docs atualizados, migração Alembic quando aplicável.
4. Responda em pt-BR com os achados **ordenados por severidade** (Crítico, Alto, Médio, Baixo). Cada achado traz `arquivo:linha`, problema, cenário concreto e correção sugerida. Termine com o veredito: **Aprovar** / **Aprovar com ajustes** / **Bloquear**.

Não altere arquivos. Esta é uma revisão.
