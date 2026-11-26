"""Importação do CSV exportado do YouTube Studio (Analytics > Receita), F4-T11.

Esta parte é pura (sem banco nem rede): detecta o dialeto, mapeia os cabeçalhos e lê as linhas.
Os valores são **estimativas** do Studio e viram `Decimal` (nunca `float`). Cabeçalho ausente ou
linha inválida gera `DomainError("import.invalid_csv")` em pt-BR, com o número da linha.

Dialeto: decidido pela linha de cabeçalho. Se ela tem mais `;` que `,`, o separador é `;` e o
decimal é `,` (pt-BR regional); senão o separador é `,` e o decimal é `.`. Valores com separador
de milhar só são aceitos no formato do dialeto (`1.234,56` em `;`, `1,234.56` em `,`); qualquer
outra forma é rejeitada, para não converter um valor errado em silêncio. Exceção: no dialeto `,`
um valor entre aspas como `"1,23"` (uma vírgula e 1 ou 2 casas) é lido como decimal.

Codificação: UTF-8 (com ou sem BOM); se não for, tenta cp1252 (Excel em português). UTF-16 é
recusado com mensagem clara. Datas: `AAAA-MM-DD` ou `dd/mm/aaaa`; data futura é erro. Valores
são aceitos de 0 até 10^10 (exclusive). Há limite de linhas e de vídeos distintos por arquivo.
"""

import asyncio
import csv
import io
import re
import unicodedata
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.publication import Publication
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.domain.errors import DomainError
from autochannel.pipeline.fx import to_usd
from autochannel.pipeline.revenue import RevenueEntryIn, UpsertResult, upsert_entry

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_VIDEOS = 2000
MAX_AMOUNT = Decimal(10) ** 10  # exclusivo; cabe em Numeric(14, 4)
IN_BATCH = 500  # limite de variáveis do SQLite: consulta de vídeos em lotes
ACCEPTED_CONTENT_TYPES = frozenset(
    {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"}
)
# Cabeçalho normalizado (minúsculas, sem acento, sem a moeda entre parênteses) -> campo interno.
HEADER_FIELDS = {
    "data": "date",
    "date": "date",
    "receita estimada": "estimated_revenue",
    "estimated revenue": "estimated_revenue",
    "receita estimada de anuncios": "ad_revenue",
    "estimated ad revenue": "ad_revenue",
    "cpm": "cpm",
    "id do video": "video_id",
    "video id": "video_id",
    "titulo do video": "video_title",
    "video title": "video_title",
}
REQUIRED_LABELS = {"date": "Data", "estimated_revenue": "Receita estimada (USD)"}
TOTAL_LABELS = frozenset({"total", "totais"})
_CURRENCY_SUFFIX = re.compile(r"\(([A-Za-z]{3})\)\s*$")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_BR_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_EN_COMMA_DECIMAL = re.compile(r"-?\d+,\d{1,2}")
# Valores aceitos por dialeto (sinal opcional; milhar só no formato do dialeto).
_PT_AMOUNT = re.compile(r"-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
_EN_AMOUNT = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
_QUANT = Decimal("0.0001")


@dataclass(frozen=True)
class Dialect:
    delimiter: str
    decimal: str


@dataclass(frozen=True)
class StudioRow:
    line: int
    day: date
    total: Decimal
    ads: Decimal | None
    cpm: str | None
    currency: str
    video_id: str | None
    video_title: str | None


@dataclass(frozen=True)
class ParsedCsv:
    rows: list[StudioRow]
    ignored_columns: list[str]
    has_video: bool
    currency: str
    has_ad_column: bool
    has_title: bool = False


def _invalid(message: str) -> DomainError:
    return DomainError(
        code="import.invalid_csv",
        title="CSV inválido",
        status=422,
        errors=[{"field": "file", "message": message}],
    )


def detect_dialect(header_line: str) -> Dialect:
    if header_line.count(";") > header_line.count(","):
        return Dialect(delimiter=";", decimal=",")
    return Dialect(delimiter=",", decimal=".")


def normalize_header(raw: str) -> tuple[str, str | None]:
    """Devolve (nome normalizado, moeda entre parênteses ou None). Ex.: 'Receita estimada (USD)'."""
    text = raw.strip().lstrip("﻿")
    match = _CURRENCY_SUFFIX.search(text)
    currency = match.group(1).upper() if match else None
    base = _CURRENCY_SUFFIX.sub("", text).strip()
    decomposed = unicodedata.normalize("NFKD", base)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.lower().split()), currency


def parse_amount(raw: str, decimal: str) -> Decimal:
    """Converte um valor do Studio em `Decimal` com 4 casas.

    Levanta `ValueError` se o valor não estiver no formato do dialeto.
    """
    value = raw.strip()
    pattern = _PT_AMOUNT if decimal == "," else _EN_AMOUNT
    if decimal == "." and _EN_COMMA_DECIMAL.fullmatch(value):
        value = value.replace(",", ".")  # "1,23" entre aspas num arquivo de separador ","
    elif not pattern.fullmatch(value):
        raise ValueError(f"valor inválido: {raw!r}")
    thousands = "." if decimal == "," else ","
    normalized = value.replace(thousands, "").replace(decimal, ".")
    try:
        return Decimal(normalized).quantize(_QUANT)
    except InvalidOperation as exc:  # pragma: no cover - a regex já barra o caso
        raise ValueError(f"valor inválido: {raw!r}") from exc


def _parse_day(raw: str, line: int, today: date | None) -> date:
    value = raw.strip()
    br = _BR_DATE.fullmatch(value)
    if not _ISO_DATE.fullmatch(value) and br is None:
        raise _invalid(f"linha {line}: data inválida ({value!r}); use AAAA-MM-DD ou dd/mm/aaaa")
    try:
        day = (
            date(int(br.group(3)), int(br.group(2)), int(br.group(1)))
            if br is not None
            else date.fromisoformat(value)
        )
    except ValueError as exc:
        raise _invalid(f"linha {line}: data inexistente ({value!r})") from exc
    if today is not None and day > today:
        raise _invalid(
            f"linha {line}: data no futuro ({value!r}); o Studio só exporta dias passados"
        )
    return day


def _parse_money(raw: str, decimal: str, label: str, line: int) -> Decimal:
    try:
        value = parse_amount(raw, decimal)
    except ValueError as exc:
        raise _invalid(f"linha {line}: valor inválido em '{label}' ({raw.strip()!r})") from exc
    if value < 0 or value >= MAX_AMOUNT:
        raise _invalid(f"linha {line}: valor fora do intervalo em '{label}' ({raw.strip()!r})")
    return value


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:4096]:
        raise _invalid("o arquivo está em UTF-16; exporte ou salve de novo como CSV UTF-8")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252")  # Excel em português salva assim
    except UnicodeDecodeError as exc:
        raise _invalid(
            "o arquivo precisa estar em UTF-8 (salve ou exporte de novo como CSV UTF-8)"
        ) from exc


def parse_studio_csv(raw: bytes, *, today: date | None = None) -> ParsedCsv:
    """Lê o CSV do Studio (UTF-8 com ou sem BOM; cp1252 como alternativa).

    Com `today`, datas depois dele são erro. Levanta `DomainError` se não for válido.
    """
    text = _decode(raw)
    header_line = next((line for line in text.splitlines() if line.strip()), "")
    dialect = detect_dialect(header_line)
    reader = csv.reader(io.StringIO(text), delimiter=dialect.delimiter)

    header: list[str] | None = None
    columns: dict[int, str] = {}
    ignored: list[str] = []
    currency_by_field: dict[str, str | None] = {}
    rows: list[StudioRow] = []
    for cells in reader:
        line = reader.line_num
        if not any(cell.strip() for cell in cells):
            continue
        if header is None:
            header = cells
            for index, name in enumerate(cells):
                field, currency = _map_header(name)
                if field is None:
                    if name.strip():
                        ignored.append(name.strip())
                    continue
                if field not in columns.values():
                    columns[index] = field
                    currency_by_field[field] = currency
                elif name.strip():
                    ignored.append(name.strip())  # coluna repetida: vale a primeira
            _check_required(columns)
            continue
        if any(cell.strip().lower() in TOTAL_LABELS for cell in cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise _invalid(f"o arquivo tem mais de {MAX_ROWS} linhas de dados; divida o período")
        rows.append(_build_row(cells, columns, dialect, currency_by_field, line, today))

    if header is None:
        raise _invalid("o arquivo está vazio")
    revenue_currency = currency_by_field["estimated_revenue"]
    if not revenue_currency:
        raise _invalid(
            "a coluna 'Receita estimada' precisa informar a moeda entre parênteses, "
            "por exemplo (USD)"
        )
    ad_currency = currency_by_field.get("ad_revenue")
    if ad_currency and ad_currency != revenue_currency:
        raise _invalid("a moeda da receita de anúncios é diferente da moeda da receita estimada")
    if not rows:
        raise _invalid("o arquivo não tem linhas de dados")
    has_video = "video_id" in columns.values()
    if has_video and len({row.video_id for row in rows if row.video_id}) > MAX_VIDEOS:
        raise _invalid(f"o arquivo tem mais de {MAX_VIDEOS} vídeos distintos; divida o período")
    return ParsedCsv(
        rows=rows,
        ignored_columns=ignored,
        has_video=has_video,
        currency=revenue_currency,
        has_ad_column="ad_revenue" in columns.values(),
        has_title="video_title" in columns.values(),
    )


def _map_header(name: str) -> tuple[str | None, str | None]:
    field_name, currency = normalize_header(name)
    return HEADER_FIELDS.get(field_name), currency


def _check_required(columns: dict[int, str]) -> None:
    present = set(columns.values())
    missing = [label for key, label in REQUIRED_LABELS.items() if key not in present]
    if missing:
        raise _invalid("o CSV não tem as colunas obrigatórias: " + ", ".join(missing))


def _build_row(
    cells: list[str],
    columns: dict[int, str],
    dialect: Dialect,
    currency_by_field: dict[str, str | None],
    line: int,
    today: date | None,
) -> StudioRow:
    values = {field: cells[index] if index < len(cells) else "" for index, field in columns.items()}
    day = _parse_day(values["date"], line, today)
    total_raw = values["estimated_revenue"]
    if not total_raw.strip():
        raise _invalid(f"linha {line}: receita estimada vazia")
    total = _parse_money(total_raw, dialect.decimal, "Receita estimada", line)
    ads_raw = values.get("ad_revenue", "")
    ads = (
        _parse_money(ads_raw, dialect.decimal, "Receita de anúncios", line)
        if ads_raw.strip()
        else None
    )
    if "ad_revenue" in values and ads is None:
        ads = Decimal("0")
    cpm_raw = values.get("cpm", "").strip()
    cpm = str(_parse_money(cpm_raw, dialect.decimal, "CPM", line)) if cpm_raw else None
    video_id = values.get("video_id", "").strip() or None
    video_title = values.get("video_title", "").strip() or None
    return StudioRow(
        line=line,
        day=day,
        total=total,
        ads=ads,
        cpm=cpm,
        currency=currency_by_field["estimated_revenue"] or "",
        video_id=video_id,
        video_title=video_title,
    )


SOURCE_STUDIO = "studio_csv"
STREAM_ADS = "ads"
STREAM_OTHER = "other"


@dataclass(frozen=True)
class PlannedRow:
    """Uma linha do CSV já convertida em entradas de receita (ainda sem gravar)."""

    line: int
    day: date
    entries: list[RevenueEntryIn]


def plan_entries(
    project_id: uuid.UUID,
    parsed: ParsedCsv,
    publications: Mapping[str, uuid.UUID],
    fx_rate: Decimal | None = None,
) -> tuple[list[PlannedRow], list[str]]:
    """Gera as entradas `studio_csv` de cada linha e os avisos para a prévia.

    Fluxos: `ads` (receita de anúncios, quando a coluna existe) e `other` (total menos anúncios,
    mín. 0), a mesma convenção do coletor da API (F4-T10). Com coluna de vídeo, cada linha vira
    uma entrada da publicação com o mesmo `external_id`. Vídeo sem correspondência é ignorado e
    avisado, porque a entrada do canal teria a mesma chave natural para vários vídeos do dia.
    Dia (ou dia e vídeo) repetido no arquivo é erro: não há qual valor escolher.
    Moeda diferente de USD só tem valor em USD (e entra no painel) com `fx_rate`; sem ela as
    linhas são gravadas e um aviso é devolvido. Anúncios maiores que o total deixam `other` em 0
    (o total é a fonte de verdade) e também geram aviso.
    """
    planned: list[PlannedRow] = []
    warnings: list[str] = []
    seen: set[tuple[date, str | None]] = set()
    negative_lines: list[int] = []
    if not parsed.has_ad_column:
        warnings.append(
            "sem coluna de receita de anúncios: a receita inteira foi gravada como 'outros'"
        )
    for row in parsed.rows:
        publication_id: uuid.UUID | None = None
        if parsed.has_video:
            video_id = row.video_id or ""
            if not video_id:
                raise _invalid(f"linha {row.line}: ID do vídeo vazio")
            key = (row.day, video_id)
            if key in seen:
                raise _invalid(
                    f"linha {row.line}: o vídeo {video_id} aparece mais de uma vez no dia"
                )
            seen.add(key)
            publication_id = publications.get(video_id)
            if publication_id is None:
                label = row.video_title or video_id
                warnings.append(f"linha {row.line}: vídeo não encontrado no projeto: {label}")
                continue
        elif (row.day, None) in seen:
            if parsed.has_title:
                hint = (
                    "o arquivo tem uma linha por vídeo, mas falta a coluna 'ID do vídeo'; "
                    "exporte de novo incluindo o ID do vídeo"
                )
            else:
                hint = "exporte só por data (sem outra dimensão, como país ou dispositivo)"
            raise _invalid(
                f"linha {row.line}: a data {row.day.isoformat()} aparece mais de uma vez; {hint}"
            )
        else:
            seen.add((row.day, None))
        if row.ads is not None and row.ads > row.total:
            negative_lines.append(row.line)
        planned.append(
            PlannedRow(
                line=row.line,
                day=row.day,
                entries=_entries_for_row(project_id, row, publication_id, fx_rate),
            )
        )
    if negative_lines:
        shown = ", ".join(str(line) for line in negative_lines[:5])
        extra = "" if len(negative_lines) <= 5 else f" e mais {len(negative_lines) - 5}"
        warnings.append(
            f"linha(s) {shown}{extra}: a receita de anúncios passa do total; "
            "'outros' ficou em 0 e vale o total do arquivo como referência"
        )
    if planned and parsed.currency != "USD" and fx_rate is None:
        warnings.append(
            f"a receita está em {parsed.currency} e não há taxa de câmbio: as {len(planned)} "
            "linha(s) foram gravadas, mas não entram no painel até você informar a taxa "
            "(quantas unidades da moeda valem 1 USD)"
        )
    return planned, warnings


def _entries_for_row(
    project_id: uuid.UUID,
    row: StudioRow,
    publication_id: uuid.UUID | None,
    fx_rate: Decimal | None = None,
) -> list[RevenueEntryIn]:
    ads = row.ads if row.ads is not None else Decimal("0")
    other = max(row.total - ads, Decimal("0"))
    streams: list[tuple[str, Decimal, dict[str, Any] | None]] = []
    if row.ads is not None:
        streams.append((STREAM_ADS, row.ads, {"cpm": row.cpm} if row.cpm else None))
    streams.append((STREAM_OTHER, other, None))
    usd = row.currency == "USD"
    rate = None if usd else fx_rate
    return [
        RevenueEntryIn(
            project_id=project_id,
            source=SOURCE_STUDIO,
            stream=stream,
            occurred_on=row.day,
            amount=amount,
            currency=row.currency,
            amount_usd=amount if usd else (to_usd(amount, row.currency, rate) if rate else None),
            fx_rate=rate,
            is_estimated=True,
            publication_id=publication_id,
            metrics=metrics,
        )
        for stream, amount, metrics in streams
    ]


@dataclass(frozen=True)
class ImportResult:
    rows: int
    inserted: int
    updated: int
    unchanged: int
    ignored_columns: list[str]
    warnings: list[str]


async def _publications_by_video(
    session: AsyncSession, project_id: uuid.UUID, video_ids: set[str]
) -> dict[str, uuid.UUID]:
    if not video_ids:
        return {}
    found: dict[str, uuid.UUID] = {}
    ordered = sorted(video_ids)
    for start in range(0, len(ordered), IN_BATCH):
        rows = await session.execute(
            select(Publication.external_id, Publication.id).where(
                Publication.project_id == project_id,
                Publication.platform == "youtube",
                Publication.external_id.in_(ordered[start : start + IN_BATCH]),
            )
        )
        found.update({external_id: pub_id for external_id, pub_id in rows.all() if external_id})
    return found


def _row_state(states: list[UpsertResult]) -> UpsertResult:
    if "inserted" in states:
        return "inserted"
    if "updated" in states:
        return "updated"
    return "unchanged"


async def import_studio_csv(
    session: AsyncSession,
    project_id: uuid.UUID,
    raw: bytes,
    *,
    now: datetime,
    fx_rate: Decimal | None = None,
    default_fx: tuple[str, Decimal] | None = None,
) -> ImportResult:
    """Grava as entradas do CSV pela chave natural. Não faz commit: quem chama decide.

    Reimportar o mesmo arquivo dá `unchanged` em tudo. Dias que já têm dado da API continuam
    gravados; a leitura do painel (`pick_effective`) usa o Studio nesses dias e avisamos aqui.
    `fx_rate` (unidades da moeda do arquivo por 1 USD) converte moedas != USD; sem ela vale
    `default_fx` (moeda, taxa) das Configurações, se a moeda for a mesma do arquivo.
    O parse roda em outra thread, para não travar o laço de eventos.
    """
    parsed = await asyncio.to_thread(parse_studio_csv, raw, today=now.date())
    default_used = False
    if fx_rate is None and default_fx is not None and default_fx[0] == parsed.currency:
        fx_rate = default_fx[1]
        default_used = parsed.currency != "USD"
    video_ids = {row.video_id for row in parsed.rows if row.video_id}
    publications = await _publications_by_video(session, project_id, video_ids)
    planned, warnings = plan_entries(project_id, parsed, publications, fx_rate)
    if default_used:
        warnings.append(f"usada a taxa padrão das Configurações ({fx_rate} por USD)")

    counts: dict[UpsertResult, int] = {"inserted": 0, "updated": 0, "unchanged": 0}
    for planned_row in planned:
        states = [await upsert_entry(session, entry, now=now) for entry in planned_row.entries]
        counts[_row_state(states)] += 1

    days = {planned_row.day for planned_row in planned}
    if days:
        api_days = await session.scalar(
            select(func.count(func.distinct(RevenueEntry.occurred_on))).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.source == "youtube_api",
                RevenueEntry.occurred_on.in_(days),
            )
        )
        if api_days:
            warnings.append(
                f"{api_days} dia(s) já têm dado da API: o painel usa o Studio nesses dias"
            )
    return ImportResult(
        rows=len(parsed.rows),
        inserted=counts["inserted"],
        updated=counts["updated"],
        unchanged=counts["unchanged"],
        ignored_columns=parsed.ignored_columns,
        warnings=warnings,
    )
