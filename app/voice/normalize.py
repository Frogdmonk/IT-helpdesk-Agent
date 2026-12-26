"""Turns spoken employee IDs into their written form, such as "E one oh two" into E102."""

import re

_DIGITS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip
_DIGIT = r"(?:zero|one|oh|o|two|three|four|five|six|seven|eight|nine|\d)"
_UNIT = r"(?:one|two|three|four|five|six|seven|eight|nine)"
_SPELLED = re.compile(rf"\be[\s.,-]*({_DIGIT}(?:[\s.,-]*{_DIGIT}){{2}})\b", re.IGNORECASE)
_HUNDREDS = re.compile(
    rf"\be[\s.,-]*({_UNIT})\s+hundred(?:\s+(?:and\s+)?({_UNIT}))?\b"
    # Leave numbers like "one hundred and twelve" alone rather than guess the wrong ID.
    rf"(?!\s+(?:and\s+)?(?:{_DIGIT}|ten|eleven|twelve|\w+teen|\w+ty)\b)",
    re.IGNORECASE,
)


def normalize_transcript(text: str) -> str:
    def spelled(match: re.Match[str]) -> str:
        digits = re.findall(_DIGIT, match[1], re.IGNORECASE)
        return "E" + "".join(_DIGITS.get(d.lower(), d) for d in digits)

    def hundreds(match: re.Match[str]) -> str:
        unit = _DIGITS[match[2].lower()] if match[2] else "0"
        return f"E{_DIGITS[match[1].lower()]}0{unit}"

    return _SPELLED.sub(spelled, _HUNDREDS.sub(hundreds, text)).strip()
