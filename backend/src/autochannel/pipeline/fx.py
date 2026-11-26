"""Conversão de moeda para USD com a taxa informada pelo usuário (F4-T12, passo 1).

Função pura, sem rede: não há consulta a serviço de câmbio (orçamento zero). `fx_rate` é quanto
vale 1 USD na moeda do lançamento (ex.: BRL 5,00 por USD). Dinheiro é sempre `Decimal`, com 4
casas e arredondamento bancário (`ROUND_HALF_EVEN`), a mesma precisão de `Numeric(14, 4)`.
"""

from decimal import ROUND_HALF_EVEN, Decimal

from autochannel.domain.errors import DomainError

_QUANT = Decimal("0.0001")


def to_usd(amount: Decimal, currency: str, fx_rate: Decimal | None) -> Decimal:
    """Converte `amount` (na moeda `currency`) para USD.

    USD não exige taxa e é devolvido só com as 4 casas. Para as demais moedas a taxa é
    obrigatória e precisa ser maior que zero; sem ela levanta `DomainError("fx.rate_required")`.
    """
    if currency.upper() == "USD":
        return amount.quantize(_QUANT, rounding=ROUND_HALF_EVEN)
    if fx_rate is None or fx_rate <= 0:
        raise DomainError(
            code="fx.rate_required",
            title="Taxa de câmbio obrigatória",
            status=422,
            detail=f"informe quantas unidades de {currency.upper()} valem 1 USD",
            errors=[{"field": "fx_rate", "message": "taxa obrigatória e maior que zero"}],
        )
    return (amount / fx_rate).quantize(_QUANT, rounding=ROUND_HALF_EVEN)
