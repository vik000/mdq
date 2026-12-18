"""Epic 8 / E8.1k: variable uses in the public API (for mdq_reader R19, Rename a variable).

`mdq.variable_uses(text)` lists every place one source file names a variable, in source order, with code point
offsets covering the name as written: `{{name}}` in text ("text") and in container attribute values ("attribute"),
the variable of `:::if`/`:::for` ("condition"), and calc names: a metadata variable ("calc"), an assignment
("calc_result", as `calc.x`) and a reference to an earlier assignment of the block ("calc_local", as `calc.x`).
Nothing is evaluated. Loop variables are not document variables. Malformed input raises, so a list is never partial.

The key property: replacing every use of a variable (and its declaration) compiles to exactly the same output.
"""
import mdq
import mdq._internal as internal
import pytest
from hypothesis import given, settings, strategies as st

pytestmark = pytest.mark.unit

DOC = """---
title: T
variables:
  price: 120 EUR
  rows: [1, 2]
  flag: 'yes'
  site:
    name: Barn
---
# {{document.title}}

Price {{ price }}, not `{{price}}` nor \\{{price}}.

:::note {title="Cost {{price}}" optional="true"}
In note {{site.name}}.
:::

:::if {var="flag" equals="yes"}
Shown {{price}}.
:::

:::for {each="rows" as="row"}
Row {{row}} of {{price}}.
:::

```calc
net = price * 2
price = net + 1 EUR
total = price + net
```

Total {{calc.total}}.

    {{price}} in indented code
"""

EXPECTED = [
    ("text", "document.title", "document.title"),
    ("text", "price", "price"),
    ("attribute", "price", "price"),
    ("text", "site.name", "site.name"),
    ("condition", "flag", "flag"),
    ("text", "price", "price"),
    ("condition", "rows", "rows"),
    ("text", "price", "price"),
    ("calc_result", "calc.net", "net"),
    ("calc", "price", "price"),
    ("calc_result", "calc.price", "price"),
    ("calc_local", "calc.net", "net"),
    ("calc_result", "calc.total", "total"),
    ("calc_local", "calc.price", "price"),
    ("calc_local", "calc.net", "net"),
    ("text", "calc.total", "calc.total"),
]


def test_every_kind_in_source_order():
    uses = mdq.variable_uses(DOC)
    assert [(u.kind, u.name, DOC[u.start:u.end]) for u in uses] == EXPECTED
    assert [u.start for u in uses] == sorted(u.start for u in uses)


def test_line_and_column_locate_start():
    lines = DOC.split("\n")
    for u in mdq.variable_uses(DOC):
        line = lines[u.line - 1]
        assert line[u.column - 1:u.column - 1 + (u.end - u.start)] == DOC[u.start:u.end]


def test_internal_matches_public():
    raw = internal.variable_uses(DOC)
    assert [(r["kind"], r["name"], r["start"], r["end"], r["line"], r["column"]) for r in raw] == \
        [(u.kind, u.name, u.start, u.end, u.line, u.column) for u in mdq.variable_uses(DOC)]


def test_the_front_matter_is_not_scanned():
    text = "---\nnote: '{{price}}'\n---\nBody {{price}}.\n"
    assert [(u.line, u.name) for u in mdq.variable_uses(text)] == [(4, "price")]


def test_offsets_count_code_points():
    text = "Café 😀 {{x}} and ü{{y.z}}\n"
    uses = mdq.variable_uses(text)
    assert [text[u.start:u.end] for u in uses] == ["x", "y.z"]
    assert uses[0].column == 10


def test_crlf_lines():
    text = "---\r\nvariables:\r\n  a: 1\r\n---\r\nA {{a}}\r\n\r\n```calc\r\nb = a + 1\r\n```\r\n\r\n{{calc.b}}\r\n"
    uses = mdq.variable_uses(text)
    assert [(u.kind, text[u.start:u.end], u.line) for u in uses] == [
        ("text", "a", 5), ("calc_result", "b", 8), ("calc", "a", 8), ("text", "calc.b", 11)]


def test_loop_variables_are_left_out_only_inside_their_loop():
    text = ':::for {each="items" as="item"}\n{{item.name}} {{other}}\n:::\n\nAfter {{item}}.\n'
    assert [(u.kind, u.name) for u in mdq.variable_uses(text)] == [
        ("condition", "items"), ("text", "other"), ("text", "item")]


def test_nested_containers_and_escaped_quotes_in_attributes():
    text = ':::callout {type="note" title="a \\"q\\" {{x}}"}\n::::callout {type="tip"}\n{{y}}\n::::\n:::\n'
    uses = mdq.variable_uses(text)
    assert [(u.kind, u.name, text[u.start:u.end]) for u in uses] == [("attribute", "x", "x"), ("text", "y", "y")]


def test_a_name_used_on_its_own_assignment_line_is_the_metadata_variable():
    text = "```calc\nx = x + 1\ny = x\n```\n"
    assert [(u.kind, u.name) for u in mdq.variable_uses(text)] == [
        ("calc_result", "calc.x"), ("calc", "x"), ("calc_result", "calc.y"), ("calc_local", "calc.x")]


def test_units_and_currencies_are_not_names():
    text = "```calc\nd = 5 km to m\ne = 3 EUR\nf = d * rate\n```\n"
    assert [(u.kind, u.name) for u in mdq.variable_uses(text)] == [
        ("calc_result", "calc.d"), ("calc_result", "calc.e"), ("calc_result", "calc.f"), ("calc_local", "calc.d"),
        ("calc", "rate")]


def test_other_code_is_not_scanned():
    text = "```python\nx = price\n```\n\n~~~calc\na = 1\n~~~\n\n<div>{{h}}</div>\n"
    assert [(u.kind, u.name) for u in mdq.variable_uses(text)] == [("calc_result", "calc.a")]


@pytest.mark.parametrize("text, code", [
    ("Bad {{ 1x }}.\n", "MDQ_INVALID_SYNTAX"),
    ("```calc\nx = 1 +\n```\n", "MDQ_CALC_ERROR"),
    ("```calc\nx = 1 ; y = 2\n```\n", "MDQ_CALC_ERROR"),
    ("> ```calc\n> x = 1\n> ```\n", "MDQ_UNSUPPORTED_FEATURE"),
    (":::callout {type=\"note\"\nx\n:::\n", "MDQ_INVALID_SYNTAX"),
])
def test_malformed_input_raises_with_a_line(text, code):
    with pytest.raises(mdq.MdqError) as e:
        mdq.variable_uses(text)
    assert e.value.code == code
    assert e.value.line is not None


def test_type_errors():
    with pytest.raises(TypeError):
        mdq.variable_uses(b"x")  # type: ignore[arg-type]


def test_empty_and_plain_texts():
    assert mdq.variable_uses("") == ()
    assert mdq.variable_uses("# Just text\n") == ()


def rename(text, old, new):
    """Rename variable `old` to `new` everywhere, from the uses (declaration through set/rename_metadata)."""
    out = text
    for u in sorted(mdq.variable_uses(text), key=lambda u: -u.start):
        written = text[u.start:u.end]
        if u.kind in ("text", "attribute", "condition", "calc") and (u.name == old or u.name.startswith(old + ".")):
            out = out[:u.start] + new + written[len(old):] + out[u.end:]
    return mdq.rename_metadata(out, ("variables", old), new)


def test_renaming_from_the_uses_compiles_to_the_same_output():
    before = mdq.compile("d.md", mdq.MemoryFS({"d.md": DOC}), profile="rich")
    for old, new in [("price", "cost"), ("site", "place"), ("flag", "shown"), ("rows", "lines")]:
        renamed = rename(DOC, old, new)
        assert renamed != DOC
        after = mdq.compile("d.md", mdq.MemoryFS({"d.md": renamed}), profile="rich")
        assert after.markdown == before.markdown, old
        assert [u for u in mdq.variable_uses(renamed) if u.name == old or u.name.startswith(old + ".")] == []


def test_renaming_a_calc_result_from_the_uses():
    out = DOC
    for u in sorted(mdq.variable_uses(DOC), key=lambda u: -u.start):
        if u.name == "calc.net":
            written = DOC[u.start:u.end]
            out = out[:u.start] + ("calc.gross" if written == "calc.net" else "gross") + out[u.end:]
    assert "gross = price * 2" in out
    before = mdq.compile("d.md", mdq.MemoryFS({"d.md": DOC}), profile="rich").markdown
    assert mdq.compile("d.md", mdq.MemoryFS({"d.md": out}), profile="rich").markdown == before


NAMES = st.sampled_from(["a", "b", "c_d", "e1"])
PIECES = st.one_of(
    st.builds(lambda n: f"{{{{{n}}}}}", NAMES),
    st.builds(lambda n: f"`{{{{{n}}}}}`", NAMES),
    st.sampled_from([" ", "x", "\n", "é", "\\{{", "**", "\n\n"]),
)


@settings(max_examples=200, deadline=None)
@given(st.lists(PIECES, max_size=30))
def test_every_live_reference_is_found(pieces):
    text = "".join(pieces)
    try:
        uses = mdq.variable_uses(text)
    except mdq.MdqError:
        return
    for u in uses:
        assert u.kind == "text"
        assert text[u.start:u.end] == u.name
        assert text[u.start - 2:u.start] == "{{"
    # the same as the compiler's own scan
    found = internal.directive_scan(text, 1)
    assert [d["name"] for d in found] == [u.name for u in uses]
