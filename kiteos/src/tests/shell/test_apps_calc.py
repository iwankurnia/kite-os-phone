"""The Calculator's parser and formatter (no GTK)."""
import os
import sys
from decimal import Decimal

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps.calcparse import CalcError, evaluate, format_number, to_display  # noqa: E402


def calc(text, **kw):
    return format_number(evaluate(text, **kw))


@pytest.mark.parametrize("text,want", [
    ("1+2", "3"), ("0.1+0.2", "0.3"), ("0.3-0.1", "0.2"), ("1.1*1.1", "1.21"),
    ("2+3*4", "14"), ("(2+3)*4", "20"), ("2*3+4*5", "26"), ("10-4-3", "3"),
    ("100/8/5", "2.5"), ("2^10", "1024"), ("2^3^2", "512"), ("-2^2", "-4"), ("(-2)^2", "4"),
    ("2^-2", "0.25"), ("-3+5", "2"), ("--3", "3"), ("+4", "4"), ("2*-3", "-6"),
    ("1/3", "0.3333333333333333"), ("2/3", "0.6666666666666667"), ("10/4", "2.5"),
    ("sqrt(16)", "4"), ("sqrt(2)", "1.414213562373095"), ("√9", "3"), ("sqrt(9)+1", "4"),
    ("50%", "0.5"), ("200+10%", "220"), ("200-10%", "180"), ("200*10%", "20"), ("10%%", "0.001"),
    ("2(3+4)", "14"), ("(1+1)(2+2)", "8"), ("3pi", "9.42477796076938"),
    ("7×6", "42"), ("9÷3", "3"), ("5−2", "3"), ("6 x 7", "42"), (" 1 + 2 ", "3"),
    (".5+.5", "1"), ("5.", "5"), ("1e3+1", "1001"), ("2.5E-1", "0.25"),
    ("1000000*1000000", "1000000000000"), ("0.1*3", "0.3"), ("1-0.9", "0.1"),
    ("123456789*987654321", "1.219326311126353E+17"),
    # A4-20: 16 digits, as Windows' Calculator shows them
    ("1234567890123456789012345678901234567890+1", "1.234567890123457E+39"),
])
def test_values(text, want):
    assert calc(text) == want


def test_decimal_exactness():
    assert evaluate("0.1+0.2") == Decimal("0.3")
    assert evaluate("0.1*0.1") == Decimal("0.01")


def test_ans():
    assert calc("ans*2", ans=Decimal("21")) == "42"
    assert calc("ans+ans", ans="1.5") == "3"
    with pytest.raises(CalcError, match="previous answer"):
        evaluate("ans+1")


@pytest.mark.parametrize("text,message", [
    ("1/0", "Cannot divide by 0"), ("0/0", "Cannot divide by 0"), ("5/(2-2)", "Cannot divide by 0"),
    ("0^-1", "Cannot divide by 0"),
    ("sqrt(-4)", "square root of a negative"), ("(-8)^0.5", "Not a real number"),
    ("2+", "not finished"), ("*3", "Unexpected '[*]'"), ("(1+2", "Missing"), ("1+2)", "Unmatched"),
    ("2 3", "Unexpected"), ("", "Type a sum"), ("   ", "Type a sum"), ("()", "Unexpected"),
    ("1..2", "Not a number: 1..2"), ("abc", "Unknown word"), ("2&3", "Unexpected '&'"), (".", "Unexpected"),
    ("9^9^9", "too large"), ("1,5", "Not a number: 1,5"),
])
def test_errors(text, message):
    with pytest.raises(CalcError, match=message):
        evaluate(text)


def test_lenient_closes_brackets():
    assert calc("2*(3+4", lenient=True) == "14"
    assert calc("sqrt(16", lenient=True) == "4"
    with pytest.raises(CalcError):
        evaluate("2*(3+4")


@pytest.mark.parametrize("value,want", [
    ("0", "0"), ("-0", "0"), ("1.000", "1"), ("12.50", "12.5"), ("-7.25", "-7.25"),
    ("0.1234567890123456", "0.1234567890123456"), ("100000000000000", "100000000000000"),
    ("1E+15", "1000000000000000"), ("1E+16", "1E+16"), ("1.5E+20", "1.5E+20"), ("1E-10", "1E-10"),
    ("0.000001", "0.000001"), ("-2.5E-12", "-2.5E-12"), ("123456789012345678", "1.234567890123457E+17"),
    ("0.9999999999999", "0.9999999999999"), ("0.99999999999999999", "1"),
])
def test_format(value, want):
    assert format_number(Decimal(value)) == want


def test_to_display():
    assert to_display("2*3/4-1") == "2×3÷4−1"
    assert to_display("sqrt(4)") == "√(4)"


def test_a_pasted_number_with_thousands_and_pi():
    assert evaluate("1,234,567.5+1") == Decimal("1234568.5")
    assert str(evaluate("2π"))[:6] == "6.2831"
    for text in ("1,23", "1,2345", "1.234,5", ",123"):
        with pytest.raises(CalcError):
            evaluate(text)


def test_a_decimal_comma_is_never_taken_for_thousands(monkeypatch):
    for text in ("0,125+1", "0,500*2"):
        with pytest.raises(CalcError):
            evaluate(text)
    from kiteapps import calcparse
    monkeypatch.setattr(calcparse.locale, "localeconv", lambda: {"decimal_point": ","})
    assert evaluate("1,250") == Decimal("1.25")         # there, not 1250


def test_where_the_comma_is_the_decimal_mark(monkeypatch):
    from kiteapps import calcparse
    monkeypatch.setattr(calcparse.locale, "localeconv", lambda: {"decimal_point": ","})
    assert evaluate("1,5+0,25") == Decimal("1.75") and evaluate("1.5+1") == Decimal("2.5")
    assert evaluate("1.234,50") == Decimal("1234.5") and evaluate("1.234.567") == Decimal("1234567")
    assert format_number(Decimal("1.5")) == "1,5" and format_number(Decimal("1.5e30")) == "1,5E+30"
    assert evaluate(format_number(Decimal(1) / 3)) == Decimal("0.3333333333333333")     # an answer goes on as it is
    with pytest.raises(CalcError):
        evaluate("1,5,")


def test_thousands_with_points_and_what_is_no_number(monkeypatch):
    from kiteapps import calcparse

    def refused(text):
        with pytest.raises(CalcError) as e:
            evaluate(text)
        return str(e.value)
    assert refused("1.2.3") == "Not a number: 1.2.3" and refused("1,23") == "Not a number: 1,23"
    assert refused(".") == "Unexpected '.'"
    monkeypatch.setattr(calcparse.locale, "localeconv", lambda: {"decimal_point": ","})
    assert evaluate("1.000*2") == 2000 and evaluate("12.500") == 12500 and evaluate("1.000e2") == 100000
    assert evaluate("0.125") == Decimal("0.125") and evaluate("1.25") == Decimal("1.25") and evaluate("1234.500") == Decimal("1234.5")
    assert refused("3,14.15") == "Not a number: 3,14.15"            # what was typed, not "0.15"
    assert refused("1.0000.000") == "Not a number: 1.0000.000"
