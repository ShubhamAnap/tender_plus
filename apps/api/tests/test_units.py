from decimal import Decimal

import pytest

from app.services.normalise import normalise_bidder_name, parse_inr
from app.services.relevance import score_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Rs. 1.5 Lakh", Decimal("150000.00")),
        ("₹ 2,00,000", Decimal("200000.00")),
        ("1.2 Cr", Decimal("12000000.00")),
        ("INR 45000/-", Decimal("45000.00")),
        (12345, Decimal("12345")),
        ("NA", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_inr(raw, expected):
    assert parse_inr(raw) == expected


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("M/s. Sun Power Pvt. Ltd.", "Sun Power Private Limited"),
        ("ABC Energy (India) Ltd", "abc energy"),
        ("Volt & Co.", "VOLT AND"),
    ],
)
def test_normalise_bidder_name(a, b):
    assert normalise_bidder_name(a) == normalise_bidder_name(b)


def test_score_text():
    hi, matched = score_text("Supply of 10 kVA Online UPS with SMF battery bank", None)
    assert hi >= 70 and {"UPS", "Battery"} <= set(matched)
    lo, none = score_text("Housekeeping services for office", None)
    assert lo == 0 and none == []
    neg, _ = score_text("Painting and UPS room civil works", None)
    assert neg < hi
