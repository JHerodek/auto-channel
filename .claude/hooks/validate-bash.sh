#!/usr/bin/env bash
# PreToolUse (Bash): bloqueia ou pede confirmação para operações perigosas.
# Entrada: JSON do Claude Code em stdin. Saída: exit 2 bloqueia (motivo em stderr);
# JSON com permissionDecision "ask" pede confirmação; exit 0 libera.
set -u

input="$(cat)"

# Extrai tool_input.command sem depender de jq (melhor esforço; cai para o JSON inteiro).
cmd="$(printf '%s' "$input" | sed -n 's/.*"command"[[:space:]]*:[[:space:]]*"\(\([^"\\]\|\\.\)*\)".*/\1/p' | head -n 1)"
[ -z "$cmd" ] && cmd="$input"

block() {
  echo "Bloqueado pelo hook do projeto: $1" >&2
  exit 2
}

ask() {
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"%s"}}\n' "$1"
  exit 0
}

# --- Bloqueios -------------------------------------------------------------
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+push([[:space:]].*)?[[:space:]](--force|--force-with-lease|-f)([[:space:]]|=|$)'; then
  block "git push com --force reescreve o histórico remoto."
fi
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+push[[:space:]].*[[:space:]]\+[^[:space:]]+'; then
  block "git push com refspec '+' força a atualização remota."
fi
if printf '%s' "$cmd" | grep -Eq 'git[[:space:]]+reset[[:space:]].*--hard'; then
  block "git reset --hard descarta trabalho não commitado."
fi

# --- Pedir confirmação (infra e dados) ------------------------------------
if printf '%s' "$cmd" | grep -Eiq '(^|[[:space:];&|])(tofu|terraform)[[:space:]]+(apply|destroy|import|state[[:space:]]+rm)'; then
  ask "Alteração de infraestrutura (tofu/terraform)."
fi
if printf '%s' "$cmd" | grep -Eq '(^|[[:space:];&|])aws[[:space:]]+'; then
  ask "Comando na AWS (pode afetar recursos reais e custos)."
fi
if printf '%s' "$cmd" | grep -Eq 'docker[[:space:]]+(volume[[:space:]]+(rm|prune)|system[[:space:]]+prune)|docker[[:space:]]+compose[[:space:]]+down.*(-v|--volumes)'; then
  ask "Remove volumes Docker (dados locais de desenvolvimento)."
fi
if printf '%s' "$cmd" | grep -Eiq '(drop[[:space:]]+(table|database|schema)|truncate[[:space:]]+)'; then
  ask "Comando SQL destrutivo (DROP/TRUNCATE)."
fi

exit 0
