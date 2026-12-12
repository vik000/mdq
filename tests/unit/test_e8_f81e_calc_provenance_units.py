"""Epic 8 / E8.1e (F14, F15, F25): calc provenance and the unit catalogue in the public API (for mdq_reader R4).

* `CalcValue.observations`: the host-supplied FX observations a `to <currency>` conversion applied on that line
  (F15 "provenance"), as `mdq.Observation` with the rate as a Decimal. Empty for every other line, including lines
  that merely use an already converted amount.
* `mdq.unit_catalogue()`: the canonical catalogue this build evaluates with (spec/units.tsv) and its version, so a
  host can show units with their names and the catalogue version (F14 "version exposed") without `mdq._internal`.
"""
import csv
import io
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest

import mdq

pytestmark = pytest.mark.unit

FENCE = "```"
UNITS_TSV = Path(__file__).resolve().parents[2] / "spec" / "units.tsv"
OBS = [
    {"id": "o1", "from": "EUR", "to": "USD", "rate": "1.1", "observed_at": "2026-11-12T00:00:00Z", "provider": "ecb"},
    {"id": "o2", "from": "EUR", "to": "USD", "rate": "1.2", "observed_at": "2026-11-14T00:00:00Z", "provider": "ecb",
     "market": "spot"},
    {"from": "USD", "to": "GBP", "rate": "0.79", "observed_at": "2026-11-12T09:30:00+01:00", "provider": "boe"},
]


def calc(*lines):
    return FENCE + "calc\n" + "".join(l + "\n" for l in lines) + FENCE + "\n"


def results(doc, **kw):
    return {v.name: v for b in mdq.evaluate("d.md", {"d.md": doc}, **kw).calc for v in b.results}


# ---------------------------------------------------------------- provenance
def test_conversion_line_carries_the_observation_it_applied():
    doc = calc("price = 100 EUR", "usd = price to USD", "twice = usd * 2")
    r = results(doc, observations=OBS, valuation="2026-11-13T00:00:00Z")
    assert r["usd"].value == Decimal("110") and r["usd"].currency == "USD"
    assert r["usd"].observations == (
        mdq.Observation("o1", "EUR", "USD", Decimal("1.1"), "2026-11-12T00:00:00Z", "ecb", None),
    )
    assert r["price"].observations == () and r["twice"].observations == ()


def test_rate_is_a_decimal_never_a_float():
    r = results(calc("usd = 100 EUR to USD"), observations=OBS, valuation="2026-11-13T00:00:00Z")
    (o,) = r["usd"].observations
    assert type(o.rate) is Decimal and o.rate == Decimal("1.1")


def test_latest_observation_before_valuation_is_reported():
    r = results(calc("usd = 100 EUR to USD"), observations=OBS, valuation="2026-11-20T00:00:00Z")
    (o,) = r["usd"].observations
    assert (o.id, o.rate, o.market) == ("o2", Decimal("1.2"), "spot")
    assert r["usd"].value == Decimal("120")


def test_pinned_observation_is_reported():
    r = results(calc("usd = 100 EUR to USD"), observations=OBS, pins={"EUR>USD": {"id": "o1"}})
    assert r["usd"].observations[0].id == "o1"


def test_observed_at_is_kept_as_supplied_and_id_may_be_absent():
    r = results(calc("gbp = 10 USD to GBP"), observations=OBS, valuation="2026-11-13T00:00:00Z")
    (o,) = r["gbp"].observations
    assert o.id is None and o.observed_at == "2026-11-12T09:30:00+01:00" and o.provider == "boe"
    assert r["gbp"].value == Decimal("7.9")


def test_two_conversions_on_one_line_report_both_in_order():
    doc = calc("x = (100 EUR to USD) to GBP")
    r = results(doc, observations=OBS, valuation="2026-11-13T00:00:00Z")
    assert [o.id for o in r["x"].observations] == ["o1", None]
    assert r["x"].value == Decimal("86.9")


def test_same_currency_conversion_uses_no_observation():
    r = results(calc("x = 100 EUR to EUR"))
    assert r["x"].observations == ()


def test_compile_result_has_the_same_provenance():
    doc = calc("usd = 100 EUR to USD") + "v {{calc.usd}}\n"
    res = mdq.compile("d.md", {"d.md": doc}, observations=OBS, valuation="2026-11-13T00:00:00Z")
    assert res.markdown == "v 110 USD\n"
    assert res.calc[0].results[0].observations[0].id == "o1"


def test_calc_value_without_observations_is_backwards_compatible():
    v = mdq.CalcValue("total", 9, 1, "money", Decimal("580.8"), None, "EUR", "580.8 EUR")
    assert v.observations == ()
    with pytest.raises(FrozenInstanceError):
        v.observations = ()  # type: ignore[misc]


# ---------------------------------------------------------------- unit catalogue
def test_catalogue_version_matches_version_info():
    cat = mdq.unit_catalogue()
    assert cat.version == mdq.version_info()["unit_catalogue"]
    assert UNITS_TSV.read_text(encoding="utf-8").splitlines()[0].endswith(f"catalogue {cat.version} (normative data for spec/calculation-units.md)")


def test_catalogue_is_the_spec_table_in_order():
    text = "\n".join(l for l in UNITS_TSV.read_text(encoding="utf-8").splitlines() if not l.startswith("#"))
    rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
    cat = mdq.unit_catalogue()
    assert [u.symbol for u in cat.units] == [r["symbol"] for r in rows]
    for u, r in zip(cat.units, rows):
        assert (u.name, u.category, u.dimension, u.base_unit, u.kind, u.scale, u.offset) == (
            r["name"], r["category"], r["dimension"], r["base_unit"], r["kind"], r["scale"], r["offset"])


@pytest.mark.parametrize("symbol,name,category", [
    ("km", "kilometre", "length"), ("miles", "statute mile", "length"), ("degC", "degree Celsius", "temperature"),
    ("KiB", "kibibyte", "information"), ("km/h", "kilometre per hour", "speed"),
])
def test_get_by_symbol(symbol, name, category):
    u = mdq.unit_catalogue().get(symbol)
    assert u is not None and (u.symbol, u.name, u.category) == (symbol, name, category)


@pytest.mark.parametrize("symbol", ["C", "F", "KM", "mile", "EUR", "", "deltaK "])
def test_get_unknown_or_wrong_case_is_none(symbol):
    assert mdq.unit_catalogue().get(symbol) is None


def test_every_calc_result_unit_is_in_the_catalogue():
    doc = calc("a = 12 miles to km", "b = 72 degF to degC", "c = 3 kWh", "d = 2 GiB to MB", "e = 10 m / 2 s")
    cat = mdq.unit_catalogue()
    for v in results(doc).values():
        if v.unit is not None and "/" not in v.unit:
            assert cat.get(v.unit) is not None, v.unit


def test_catalogue_is_immutable():
    cat = mdq.unit_catalogue()
    with pytest.raises(FrozenInstanceError):
        cat.version = "x"  # type: ignore[misc]
    assert isinstance(cat.units, tuple)
