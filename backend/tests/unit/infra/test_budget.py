"""Alarme de orçamento do IaC (F6-T06 passo 3; infra/aws/budget.tf).

Confere que o alarme tem os 4 avisos previstos (50%, 80% e 100% do gasto real, e 100% do
previsto), que o e-mail vem de variável e que nenhum e-mail real foi escrito no código.
"""

import re
from pathlib import Path

IAC_DIR = Path(__file__).resolve().parents[4] / "infra" / "aws"
BUDGET = (IAC_DIR / "budget.tf").read_text(encoding="utf-8")


def _notifications() -> list[tuple[str, int]]:
    blocks = re.findall(r"notification\s*\{(.*?)\n\s*\}", BUDGET, flags=re.DOTALL)
    found: list[tuple[str, int]] = []
    for block in blocks:
        kind = re.search(r'notification_type\s*=\s*"(\w+)"', block)
        threshold = re.search(r"threshold\s*=\s*(\d+)", block)
        assert kind is not None
        assert threshold is not None
        found.append((kind.group(1), int(threshold.group(1))))
    return found


def test_budget_has_actual_50_80_100_and_forecast_100() -> None:
    assert sorted(_notifications()) == sorted(
        [("ACTUAL", 50), ("ACTUAL", 80), ("ACTUAL", 100), ("FORECASTED", 100)]
    )


def test_alert_email_comes_from_a_variable_not_a_literal() -> None:
    assert "subscriber_email_addresses = [var.alert_email]" in BUDGET
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", BUDGET)


def test_budget_amount_comes_from_a_variable() -> None:
    assert "var.monthly_budget_usd" in BUDGET
