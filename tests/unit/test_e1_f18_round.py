"""Epic 1 / E1.8 (F18): `round` in calc (for mdq_reader R46, Victor's decision 2026-12-23).

`x = expression round n` rounds to `n` decimal places (0 to 28), half-even, and keeps the type, unit or
currency. It binds weaker than `to`. `round` is a keyword only right after an operand, where a name was
always a syntax error, so names called `round` keep working. Decisions: G65.
"""
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

import pytest
from hypothesis import given, strategies as st

import mdq
from mdq import _internal as mi
from oracles.decimal_oracle import canonical
from oracles.expr_gen import sexpr

pytestmark = pytest.mark.unit


def text(src, variables=None):
    r = mi.calc_eval(src, variables)[-1]
    suffix = r["unit"] or r["currency"]
    return r["value"] + (" " + suffix if suffix else "")


def tree(src):
    return sexpr(mi.calc_parse(f"x = {src}")[0]["expr"])


def page(body, **kw):
    fs = mdq.MemoryFS({"p.md": body})
    return mdq.compile("p.md", fs=fs, **kw)


# ------------------------------------------------------------ values


@pytest.mark.parametrize("src, expected", [
    ("100 EUR / 3 round 2", "33.33 EUR"),
    ("200 / 3 round 2", "66.67"),
    ("200 / 3 round 0", "67"),
    ("12 miles to km round 1", "19.3 km"),
    ("71 degF to degC round 1", "21.7 degC"),
    ("5 km round 2", "5 km"),
    ("12.50 EUR round 2", "12.5 EUR"),  # no padding: output stays canonical
    ("1234567 round 0", "1234567"),
    ("0.004 round 2", "0"),
    ("-0.004 round 2", "0"),  # never "-0"
    ("9.999 round 2", "10"),
    ("99.5 round 0", "100"),
    ("1 / 3 round 28", "0.3333333333333333333333333333"),
    ("33.3% round 2", "0.33"),
    ("(1 / 3 round 2) * 3", "0.99"),  # later steps see the rounded value
    ("1 / 3 round 02", "0.33"),
])
def test_values(src, expected):
    assert text(f"x = {src}") == expected


@pytest.mark.parametrize("src, expected", [
    ("0.5", "0"), ("1.5", "2"), ("2.5", "2"), ("3.5", "4"), ("2.500001", "3"),
    ("-0.5", "0"), ("-1.5", "-2"), ("-2.5", "-2"),
])
def test_ties_go_to_the_even_digit(src, expected):
    assert text(f"x = {src} round 0") == expected


def test_a_result_is_rounded_for_later_lines():
    assert text("a = 10 / 3 round 1\nb = a * 3") == "9.9"


decimals = st.decimals(min_value=-10**12, max_value=10**12, allow_nan=False, allow_infinity=False, places=9)


@given(decimals, st.integers(0, 28))
def test_core_matches_python_quantize(d, places):
    with localcontext() as ctx:
        ctx.prec = 60
        want = d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
    assert mi.dec_round_places(format(d, "f"), places) == canonical(want)


def test_core_refuses_too_many_places():
    with pytest.raises(mdq.MdqError) as e:
        mi.dec_round_places("1", 29)
    assert e.value.code == "MDQ_CALC_ERROR"


# ------------------------------------------------------------ syntax


@pytest.mark.parametrize("src, expected", [
    ("a + b round 1", "(round (+ a b) 1)"),
    ("a to km round 1", "(round (to a km) 1)"),
    ("-a round 1", "(round (neg a) 1)"),
    ("5% round 1", "(round (% 5) 1)"),
    ("12 km round 1", "(round [12 km] 1)"),
    ("12 EUR round 1", "(round [12 EUR] 1)"),
    ("a * (b round 1)", "(* a (round b 1))"),
    ("(a round 1) to km", "(to (round a 1) km)"),
    ("(a round 2) round 1", "(round (round a 2) 1)"),
])
def test_binds_weakest(src, expected):
    assert tree(src) == expected


@pytest.mark.parametrize("src, col, words", [
    ("1 round", 12, "found end of line"),
    ("1 round a", 13, "whole number of decimal places"),
    ("1 round -1", 13, "whole number of decimal places"),
    ("1 round 1.5", 13, "found 1.5"),
    ("1 round 29", 13, "0 to 28"),
    ("1 round 99999999999999999999", 13, "0 to 28"),
    ("1 round (2)", 13, "whole number of decimal places"),
    ("1 round 2 round 1", 15, "cannot be applied twice"),
    ("a round 2 to km", 15, "`to` comes before `round`"),
    ("1 round 2 + 3", 15, "unexpected `+`"),
    ("a round 2 km", 15, "unexpected unit `km`"),
])
def test_errors_say_where(src, col, words):
    with pytest.raises(mdq.MdqError) as e:
        mi.calc_parse(f"x = {src}")
    assert (e.value.code, e.value.line, e.value.column) == ("MDQ_CALC_ERROR", 1, col)
    assert words in str(e.value)


def test_a_name_called_round_still_works():
    assert text("round = 3.14159\nx = round * 2") == "6.28318"
    assert text("round = 3.14159\nx = round round 2") == "3.14"
    assert text("x = -round", {"round": "2"}) == "-2"
    assert text("rounded = 2\nx = rounded round 0") == "2"


@pytest.mark.parametrize("src", ["1 Round 2", "1 rounded 2", "a round2"])
def test_only_the_exact_word_is_the_keyword(src):
    with pytest.raises(mdq.MdqError) as e:
        mi.calc_parse(f"x = {src}")
    assert e.value.code == "MDQ_CALC_ERROR"


# ------------------------------------------------------------ the public API


PAGE = """---
variables: {sales: 34000 EUR, orders: 1600, round: 7}
---
```calc
average = sales / orders round 1
third = sales / 3 round 2
other = round * 2
```
{{calc.average}}, {{calc.third}}, {{calc.other}}
"""


@pytest.mark.parametrize("profile", ["rich", "gfm"])
def test_a_page_shows_the_rounded_number(profile):
    r = page(PAGE, profile=profile)
    assert "21.2 EUR, 11333.33 EUR, 14" in r.markdown.replace("\\", "")


def test_the_keyword_is_not_a_variable_use():
    uses = [(u.kind, u.name, u.line) for u in mdq.variable_uses(PAGE) if u.name == "round"]
    assert uses == [("calc", "round", 7)]
