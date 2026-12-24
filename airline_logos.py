"""Offline airline-name/code resolution for the bundled worldwide logo library."""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
LOGO_DIR = BASE_DIR / "airline_logos"
CATALOG_PATH = LOGO_DIR / "catalog.json"

_IATA_RE = re.compile(r"^[A-Z0-9]{2}$")
_ICAO_RE = re.compile(r"^[A-Z]{3}$")
_ICAO_FLIGHT_RE = re.compile(r"^([A-Z]{3})(?=[\s-]*\d)")
_IATA_FLIGHT_RE = re.compile(r"^([A-Z0-9]{2})(?=[\s-]*\d)")
_FULL_FLIGHT_RE = re.compile(
    r"^(?:[A-Z]{3}|[A-Z0-9]{2})[\s-]*\d+[A-Z]?$", re.IGNORECASE
)
_BRACKETED_CODE_RE = re.compile(
    r"[\(\[]\s*([A-Z0-9]{2,3})\s*[\)\]]", re.IGNORECASE
)
_BRACKETS_RE = re.compile(r"\s*[\(\[\{][^\)\]\}]*[\)\]\}]\s*")
_EMBEDDED_FLIGHT_RE = re.compile(
    r"\b(?:[A-Z]{3}|[A-Z0-9]{2})[\s-]*\d+[A-Z]?\b", re.IGNORECASE
)

# Used only as a last-resort lookup, and only when the shortened name is unique.
# For example, "Air Astana Airlines" still resolves to Air Astana, while an
# ambiguous short name such as "China" is never guessed.
_GENERIC_NAME_WORDS = {
    "air",
    "airline",
    "airlines",
    "airways",
    "avia",
    "aviation",
    "co",
    "company",
    "corp",
    "corporation",
    "group",
    "int",
    "international",
    "jsc",
    "limited",
    "llc",
    "ltd",
    "service",
    "services",
    "the",
    "transport",
    "transportation",
}


def normalize_name(value: str) -> str:
    """Normalize spelling, punctuation, whitespace and Latin diacritics."""
    value = unicodedata.normalize("NFKD", value or "").replace("&", " and ")
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = value.casefold().replace("'", "").replace("’", "").replace("`", "")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in value).split())


def _compact_name(value: str) -> str:
    return normalize_name(value).replace(" ", "")


def _loose_name(normalized: str) -> str:
    return "".join(
        word for word in normalized.split() if word not in _GENERIC_NAME_WORDS
    )


def _valid_iata(code: str) -> bool:
    return bool(_IATA_RE.fullmatch(code)) and any(ch.isalpha() for ch in code)


def _code_from_flight(flight_code: str) -> tuple[str, str] | tuple[None, None]:
    value = (flight_code or "").strip().upper()
    if not value:
        return None, None

    match = _ICAO_FLIGHT_RE.match(value)
    if match:
        return "icao", match.group(1)

    match = _IATA_FLIGHT_RE.match(value)
    if match and _valid_iata(match.group(1)):
        return "iata", match.group(1)

    if _ICAO_RE.fullmatch(value):
        return "icao", value
    if _valid_iata(value):
        return "iata", value
    return None, None


def _code_from_airline_line(value: str) -> tuple[str, str] | tuple[None, None]:
    """Accept only a complete code/flight number, not names such as Jet2.com."""
    stripped = (value or "").strip()
    if len(stripped) in (2, 3) or _FULL_FLIGHT_RE.fullmatch(stripped):
        return _code_from_flight(stripped)
    return None, None


def _name_candidates(value: str) -> list[str]:
    raw = " ".join((value or "").strip().split())
    if not raw:
        return []

    without_flight = _EMBEDDED_FLIGHT_RE.sub(" ", raw)
    without_brackets = _BRACKETS_RE.sub(" ", without_flight)
    # Always try the complete brand name first; stripped variants are only
    # fallbacks for inputs that combine a name with a code or flight number.
    bases = [raw, without_flight, without_brackets]

    # Accept inputs such as "KC - Air Astana" and "Air Cairo / SM" without
    # splitting ordinary hyphenated airline names such as K-Mile Air.
    for separator in (" / ", " | ", " - ", " – ", " — "):
        for base in tuple(bases):
            if separator in base:
                bases.extend(part for part in base.split(separator) if part.strip())

    candidates: list[str] = []
    seen: set[str] = set()

    def add(text: str):
        normalized = normalize_name(text)
        if normalized and normalized not in seen:
            seen.add(normalized)
            candidates.append(normalized)

    for base in bases:
        add(base)
        words = normalize_name(base).split()
        if len(words) > 1:
            if _valid_iata(words[0].upper()) or _ICAO_RE.fullmatch(words[0].upper()):
                add(" ".join(words[1:]))
            if _valid_iata(words[-1].upper()) or _ICAO_RE.fullmatch(words[-1].upper()):
                add(" ".join(words[:-1]))

    return candidates


@lru_cache(maxsize=1)
def _indexes():
    with CATALOG_PATH.open("r", encoding="utf-8") as fh:
        catalog = json.load(fh)

    by_icao = {}
    by_iata = {}
    by_canonical = {}
    by_name = {}
    by_compact = {}
    loose_candidates = {}

    for record in catalog["airlines"]:
        icao = record["icao"].upper()
        by_icao[icao] = record

        for code in record.get("iata", []):
            code = code.upper()
            if _valid_iata(code):
                by_iata.setdefault(code, []).append(record)

        canonical_forms = [record["name"], _BRACKETS_RE.sub(" ", record["name"])]
        for form in canonical_forms:
            normalized = normalize_name(form)
            if normalized:
                by_canonical.setdefault(normalized, []).append(record)

        names = [record["name"], *record.get("aliases", [])]
        # Also accept a name followed/preceded by a parenthetical code or country.
        names.extend(_BRACKETS_RE.sub(" ", name) for name in tuple(names))

        record_loose_keys = set()
        for name in names:
            normalized = normalize_name(name)
            if not normalized:
                continue
            by_name.setdefault(normalized, []).append(record)

            compact = normalized.replace(" ", "")
            if compact:
                by_compact.setdefault(compact, []).append(record)

            loose = _loose_name(normalized)
            if len(loose) >= 3:
                record_loose_keys.add(loose)

        for loose in record_loose_keys:
            loose_candidates.setdefault(loose, {})[icao] = record

    def sort_records(records):
        # De-duplicate aliases shared by multiple source catalogs, then prefer
        # current/curated records when an old IATA code has been reused.
        unique = {record["icao"]: record for record in records}
        return sorted(
            unique.values(),
            key=lambda item: (
                not item.get("active", False),
                -item.get("rank", 0),
                item["icao"],
            ),
        )

    by_iata = {key: sort_records(value) for key, value in by_iata.items()}
    by_canonical = {key: sort_records(value) for key, value in by_canonical.items()}
    by_name = {key: sort_records(value) for key, value in by_name.items()}
    by_compact = {key: sort_records(value) for key, value in by_compact.items()}
    by_loose = {
        key: next(iter(records.values()))
        for key, records in loose_candidates.items()
        if len(records) == 1
    }
    return by_icao, by_iata, by_canonical, by_name, by_compact, by_loose


def _record_for_code(kind: str | None, code: str | None):
    if not kind or not code:
        return None
    by_icao, by_iata, _, _, _, _ = _indexes()
    if kind == "icao":
        return by_icao.get(code)
    records = by_iata.get(code)
    return records[0] if records else None


def _choose_name_match(records, flight_record):
    if not records:
        return None
    if flight_record:
        for record in records:
            if record["icao"] == flight_record["icao"]:
                return record
    return records[0]


@lru_cache(maxsize=4096)
def resolve_airline(airline: str = "", flight_code: str = ""):
    """Find a catalog record by airline name, IATA/ICAO code or flight number."""
    flight_record = _record_for_code(*_code_from_flight(flight_code))
    raw = (airline or "").strip()
    if not raw:
        return flight_record

    # A complete code or flight number in the airline line can be used directly.
    # Prefix matching is reserved for the separate flight-code field so numeric
    # brand names (Jet2.com, Av8Jet, USA3000 Airlines) remain searchable names.
    kind, code = _code_from_airline_line(raw)
    direct = _record_for_code(kind, code)
    if direct:
        return direct

    _, _, by_canonical, by_name, by_compact, by_loose = _indexes()
    candidates = _name_candidates(raw)
    for normalized in candidates:
        match = _choose_name_match(by_canonical.get(normalized), flight_record)
        if match:
            return match

    for normalized in candidates:
        match = _choose_name_match(by_name.get(normalized), flight_record)
        if match:
            return match

    for normalized in candidates:
        compact = normalized.replace(" ", "")
        records = by_compact.get(compact, [])
        canonical_records = [
            record for record in records if _compact_name(record["name"]) == compact
        ]
        match = _choose_name_match(canonical_records or records, flight_record)
        if match:
            return match

    for normalized in candidates:
        match = by_loose.get(_loose_name(normalized))
        if match:
            return match

    # Finally accept a code supplied in brackets, e.g. "Flag carrier (KC)".
    for bracketed in _BRACKETED_CODE_RE.findall(raw):
        kind, code = _code_from_flight(bracketed)
        match = _record_for_code(kind, code)
        if match:
            return match

    # The flight prefix is a fallback only; an explicit recognized airline name
    # always takes precedence over the flight number.
    return flight_record


@lru_cache(maxsize=4096)
def find_airline_logo(airline: str = "", flight_code: str = "") -> Path | None:
    """Return a bundled PNG path, including code-only assets not in the catalog."""
    airline_kind, airline_code = _code_from_airline_line(airline)
    if airline_kind == "icao" and airline_code:
        # A complete ICAO code/flight in the airline line has code semantics.
        # Prefer its bundled asset so code-only files such as ITM.png and
        # UNI.png are not shadowed by the shortened names Air ITM / UNI Air.
        direct_path = LOGO_DIR / f"{airline_code}.png"
        if direct_path.is_file():
            return direct_path

    candidates = []

    record = resolve_airline(airline, flight_code)
    if record:
        candidates.append(record["icao"])

    kind, code = _code_from_flight(flight_code)
    if kind == "icao":
        candidates.append(code)
    if airline_kind == "icao":
        candidates.append(airline_code)

    for icao in dict.fromkeys(candidates):
        if not _ICAO_RE.fullmatch(icao or ""):
            continue
        path = LOGO_DIR / f"{icao}.png"
        if path.is_file():
            return path
    return None
