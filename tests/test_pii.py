import pytest

from app.guardrails.pii import redact


@pytest.mark.parametrize(
    ("text", "secret", "label"),
    [
        ("Write to priya.shah@example.com today", "priya.shah", "[EMAIL]"),
        ("Call +91 90000 00102 now", "90000", "[PHONE]"),
        ("Call 9000000102 now", "9000000102", "[PHONE]"),
        ("Call +1 415 555 0134 now", "555", "[PHONE]"),
        ("Card 4111 1111 1111 1111 on file", "1111", "[CARD]"),
        ("Card 4111-1111-1111-1111 on file", "1111", "[CARD]"),
        ("Aadhaar 2345 6789 0123", "6789", "[AADHAAR]"),
        ("PAN is ABCDE1234F", "ABCDE1234F", "[PAN]"),
        ("Account 000000000102 at the bank", "000000000102", "["),
        ("Account 123456789 at the bank", "123456789", "[BANK_ACCOUNT]"),
    ],
)
def test_personal_data_is_replaced(text, secret, label):
    result = redact(text)
    assert secret not in result
    assert label in result


@pytest.mark.parametrize(
    "text",
    [
        "E102 has 13 days left out of 24.",
        "The limit is INR 6,000 per night and cover is INR 5,00,000.",
        "Use carried-over days by 31 March 2027 (2027-03-31).",
        "Laptop LT-0102 was assigned on 2025-06-16.",
        "Email it-help@example.com or hr-help@example.com, or call extension 4357.",
        "Ticket 1001 is open. Core hours are 11:00 to 16:00.",
        "",
    ],
)
def test_ordinary_helpdesk_text_is_unchanged(text):
    assert redact(text) == text


def test_address_that_only_ends_like_a_helpdesk_address_is_replaced():
    assert redact("not-it-help@example.com") == "[EMAIL]"


@pytest.mark.parametrize(
    "text",
    [
        "+91\u202f90000\u202f00205",
        "90000\u201100205",
        "2345\u00a06789\u00a01234",
        "4111\u20131111\u20131111\u20131111",
        "900**00**00205",
        "2345 **6789** 1234",
        "ABCDE`1234`F",
        "90000\u200b00205",
        "900 000 0205",
        "first_last@example.com",
    ],
)
def test_unusual_spacing_and_markdown_do_not_hide_personal_data(text):
    result = redact(f"It is {text}, thanks")
    assert result.startswith("It is [") and result.endswith("], thanks")
