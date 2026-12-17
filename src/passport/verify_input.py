"""Validated CSV input, exact decimal scoring and cutoff semantics for verification."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from zoneinfo import ZoneInfo

UNIT_SCALE = {"USD": 0, "USDk": 3, "USDm": 6}
COLUMNS = ["series_id", "period_start", "period_end", "value", "unit"]
SERIES = re.compile(r"edgar:[A-Z0-9][A-Z0-9.-]{0,19}:(?:revenue|operating_income)(?::annual)?")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PLAIN = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
EASTERN = ZoneInfo("America/New_York")


class InputError(ValueError):
    """The caller supplied an invalid extract or cutoff."""


@dataclass(frozen=True)
class InputRow:
    line: int
    series_id: str
    start: date
    end: date
    value_text: str
    unit: str
    value: Decimal
    quantum: Decimal | None
    unit_text: str


def parse_cutoff(raw: str) -> tuple[datetime, str, str | None]:
    try:
        if ISO_DATE.fullmatch(raw):
            following = date.fromisoformat(raw) + timedelta(days=1)
            return datetime.combine(following, time.min, EASTERN).astimezone(UTC), "<", EASTERN.key
        timestamp = re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}"
            r"(?::[0-9]{2}(?:[.,][0-9]+)?)?(?:Z|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)",
            raw,
        )
        if timestamp is None:
            raise ValueError
        instant = datetime.fromisoformat(raw)
        return instant.astimezone(UTC), "<=", None
    except (ValueError, OverflowError) as exc:
        raise InputError("Use YYYY-MM-DD or an ISO timestamp with an explicit UTC offset.") from exc


def _power(value: Decimal) -> int:
    if value <= 0 or value.as_tuple().digits[0] != 1 or any(value.as_tuple().digits[1:]):
        raise ValueError("rounded_to must be a positive power of ten")
    return value.adjusted()


def parse_csv(body: bytes) -> list[InputRow]:
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("The CSV must be valid UTF-8.") from exc
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows = []
    seen = set()
    try:
        header = [cell.strip() for cell in next(reader, [])]
        if header not in (COLUMNS, [*COLUMNS, "rounded_to"]):
            raise ValueError("Expected " + ",".join(COLUMNS) + " with optional final rounded_to")
        for record in reader:
            if len(record) != len(header):
                raise ValueError("Wrong number of cells")
            fields = [cell.strip() for cell in record]
            series, start_text, end_text, number, unit = fields[:5]
            if not SERIES.fullmatch(series):
                raise ValueError("Expected a canonical EDGAR quarterly or annual series ID")
            if not ISO_DATE.fullmatch(start_text) or not ISO_DATE.fullmatch(end_text):
                raise ValueError("Expected fiscal dates as YYYY-MM-DD")
            start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
            key = (series, start, end)
            if start > end or key in seen:
                raise ValueError("Reversed fiscal interval or duplicate key")
            if not PLAIN.fullmatch(number) or not unit:
                raise ValueError("Enter a plain decimal value and a nonempty unit")
            value = Decimal(number)
            quantum = None
            if fields[5:6] and fields[5]:
                if not PLAIN.fullmatch(fields[5]):
                    raise ValueError("Expected a plain decimal rounding quantum")
                quantum = Decimal(fields[5])
                places = _power(quantum)
                digits = value.as_tuple().digits
                trailing_zeros = len(digits)
                for index, digit in enumerate(reversed(digits)):
                    if digit:
                        trailing_zeros = index
                        break
                if value and int(value.as_tuple().exponent) + trailing_zeros < places:
                    raise ValueError("Value must be a multiple of rounded_to")
            seen.add(key)
            rows.append(
                InputRow(
                    reader.line_num, series, start, end, record[3], unit, value, quantum, record[4]
                )
            )
    except (ValueError, csv.Error) as exc:
        raise InputError(f"CSV line {reader.line_num}: {exc}") from exc
    if not rows:
        raise InputError("The CSV contains no data rows.")
    return rows


def decimal_text(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    formatted = format(value, "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def score(
    value: Decimal, unit: str, quantum: Decimal | None, reference: Decimal
) -> dict[str, str | None]:
    scale = UNIT_SCALE[unit]
    numbers = [value, reference] if quantum is None else [value, reference, quantum]
    # Preserve every significant place across scaling, subtraction and half-even rounding.
    with localcontext() as ctx:
        ctx.prec = (
            max(n.adjusted() for n in numbers)
            - min(int(n.as_tuple().exponent) for n in numbers)
            + scale
            + 8
        )
        amount = value.scaleb(scale)
        target = reference
        quantum_usd = None
        tolerance = Decimal(0)
        if quantum is not None:
            quantum_usd = Decimal(1).scaleb(_power(quantum) + scale)
            target = reference.quantize(quantum_usd, rounding=ROUND_HALF_EVEN)
            tolerance = quantum_usd / 2
        status = "VALUE_MISMATCH"
        if amount == reference:
            status = "MATCH_EXACT"
        elif amount == target:
            status = "MATCH_ROUNDED"
        return {
            "status": status,
            "input_usd": decimal_text(amount),
            "delta_usd": decimal_text(amount - reference),
            "quantum_usd": decimal_text(quantum_usd) if quantum_usd is not None else None,
            "tolerance_usd": decimal_text(tolerance),
        }
