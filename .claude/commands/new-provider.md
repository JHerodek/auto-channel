---
description: Cria um novo adaptador (LLM, TTS, mídia, imagem, vídeo, publisher ou storage) seguindo as portas
argument-hint: "<tipo> <nome>, ex.: tts elevenlabs | publisher tiktok"
---

Criar adaptador: $ARGUMENTS

1. Identifique a porta em `backend/src/autochannel/providers/<tipo>/port.py` (ou `publishers/base.py` / `storage/`). Se a porta não suportar algo necessário, proponha a mudança **antes** de implementar.
2. Consulte a documentação oficial atual do serviço (Context7 ou docs oficiais): autenticação, limites, cotas, formatos, termos de uso. Anote no topo do módulo as restrições relevantes e a data de verificação.
3. Implemente `providers/<tipo>/<nome>.py`:
   - configuração via schema Pydantic do namespace correspondente (nada hardcoded);
   - credenciais lidas do módulo `secrets` (nunca de env direto, nunca logadas);
   - retries/backoff para 429/5xx, timeouts explícitos, registro em `usage_records`;
   - erros mapeados para as exceções da porta.
4. Registre o adaptador no registry e exponha-o como opção nas Configurações (global e projeto).
5. Testes: rode a **suíte de contrato** da porta contra o novo adaptador usando cassetes **sem segredos**. Nenhuma chamada real na suíte padrão; o teste real fica com `@pytest.mark.live`.
6. Se for publisher, delegue ao agente `platform-compliance` a revisão de escopos, limites e políticas.
7. Documente em `docs/referencia-tecnica/provedores.md` (e em `docs/guias/conectar-plataformas.md` para publishers).
8. Rode lint, typecheck e testes e informe o resultado. **Não faça commit sem eu pedir.**
