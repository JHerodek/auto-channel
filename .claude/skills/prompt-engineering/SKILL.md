---
name: prompt-engineering
description: Use ao criar ou ajustar os prompts de IA que o PRODUTO usa (ideação, roteiro, Short, SEO, thumbnail, guardrails, análise de retenção, resposta a comentários) em prompt_templates ou nos seeds. Não use para prompts do próprio Claude Code.
---

# Engenharia de prompts do produto

Os prompts ficam em `backend/src/autochannel/providers/llm/prompts/` (seeds) e na tabela `prompt_templates` (versionados). Formato: `system_prompt` + `user_template` com variáveis `{{...}}` + `output_schema` (JSON Schema).

## Regras
1. **Saída estruturada sempre:** defina `output_schema` e um modelo Pydantic equivalente. Chamada com response schema do Gemini e validação Pydantic; se falhar, uma nova tentativa com o erro como feedback.
2. **Variáveis do projeto, nunca texto fixo de nicho:** `{{niche}}`, `{{audience}}`, `{{tone_of_voice}}`, `{{language}}`, `{{brand_guidelines}}`, `{{guardrails}}`, `{{retention_insights}}`, `{{target_duration_s}}`.
3. **Guardrails explícitos** no system prompt quando o nicho exigir. Exemplo para saúde: linguagem educativa, sem promessa de cura, disclaimer obrigatório, sinalizar afirmações que precisam de fonte.
4. **Estrutura temporal do roteiro** (spec original): gancho (0–5 s), resumo (5–30 s), desenvolvimento em cenas de 5–8 s com `narration`, `caption` e `visual_query_en`, e CTA. Respeite `target_duration_s` (~2,5 palavras/s em pt-BR).
5. **Originalidade:** peça ângulo próprio, exemplos concretos e variação de estrutura entre vídeos, para reduzir o risco de "conteúdo repetitivo" no YPP.
6. **Nova versão, nunca editar a antiga:** incremente `version`; a produção registra `prompt_version`.
7. Prompts curtos e diretos; exemplos (*few-shot*) só se melhorarem a validação.

## Como validar
- Teste unitário com o `FakeLLMProvider` validando a renderização do template (todas as variáveis resolvidas) e o schema.
- Avaliação manual opcional via playground da UI ou teste `@pytest.mark.live` (fora da suíte padrão; consome cota).
- Registre a mudança e o motivo em `docs/referencia-tecnica/prompts.md`.
