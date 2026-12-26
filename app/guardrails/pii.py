"""Replaces personal data with labels, using Presidio pattern recognisers.

The patterns skip checksum tests on purpose: hiding a number that only looks like an
Aadhaar number is better than showing a real one that was mistyped.
"""

import unicodedata

from presidio_analyzer import Pattern, PatternRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig, RecognizerResult

HELPDESK_CONTACTS = frozenset({"hr-help@example.com", "it-help@example.com"})

# (label, pattern, score). When matches overlap, the higher score wins.
_PATTERNS = (
    ("EMAIL", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", 1.0),
    ("CARD", r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,7}(?!\d)", 0.95),
    ("PAN", r"\b[A-Z]{5}\d{4}[A-Z]\b", 0.9),
    ("AADHAAR", r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)", 0.85),
    ("PHONE", r"\+\d[\d ()-]{7,16}\d(?!\d)", 0.88),
    ("PHONE", r"(?<!\d)(?:91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)", 0.8),
    ("PHONE", r"(?<!\d)[6-9]\d{2}[ -]\d{3}[ -]?\d{4}(?!\d)", 0.8),
    ("BANK_ACCOUNT", r"(?<!\d)\d{9,19}(?!\d)", 0.6),
)

_RECOGNISERS = tuple(
    PatternRecognizer(
        supported_entity=label, name=f"{label}_{index}", patterns=[Pattern(label, regex, score)]
    )
    for index, (label, regex, score) in enumerate(_PATTERNS)
)
_OPERATORS = {
    label: OperatorConfig("replace", {"new_value": f"[{label}]"}) for label, _, _ in _PATTERNS
}
_ANONYMISER = AnonymizerEngine()


def _simplify(text: str) -> tuple[str, list[int]]:
    """Drop markdown and invisible characters, and use plain spaces, hyphens and digits.

    Also returns where each remaining character sits in the original text.
    """
    kept, positions = [], []
    for position, char in enumerate(text):
        category = unicodedata.category(char)
        if char in "*_`" or category == "Cf":
            continue
        if category == "Zs":
            char = " "
        elif category == "Pd" or char == "\u2212":  # dashes and the minus sign
            char = "-"
        else:
            plain = unicodedata.normalize("NFKC", char)
            char = plain if len(plain) == 1 else char
        kept.append(char)
        positions.append(position)
    return "".join(kept), positions


def redact(text: str) -> str:
    if not text:
        return text
    simple, positions = _simplify(text)
    spans = [
        (match, positions[match.start], positions[match.end - 1] + 1)
        for recogniser in _RECOGNISERS
        for match in recogniser.analyze(simple, recogniser.supported_entities, None)
    ]
    found = [
        RecognizerResult(match.entity_type, start, end, match.score)
        for match, start, end in spans
        if text[start:end].lower() not in HELPDESK_CONTACTS
    ]
    if not found:
        return text
    return _ANONYMISER.anonymize(text, found, _OPERATORS).text
