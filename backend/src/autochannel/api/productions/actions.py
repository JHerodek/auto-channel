"""Ações públicas da produção: nome na URL -> evento da máquina de estados (ADR-006)."""

# Ações públicas da API: nome na URL -> evento da máquina de estados.
ACTIONS: dict[str, str] = {
    "approve-idea": "approve_idea",
    "approve-script": "approve_script",
    "regenerate-script": "regenerate_script",
    "approve-storyboard": "approve_storyboard",
    "schedule": "schedule",
    "export": "export",
    "retry": "retry",
    "archive": "archive",
    "restore": "restore",
}
