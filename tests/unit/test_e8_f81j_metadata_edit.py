"""Epic 8 / E8.1j: a front-matter editor in the public API (for mdq_reader R18, Properties and sources).

`mdq.read_metadata(text)` reads one text's own metadata; `mdq.set_metadata`, `mdq.remove_metadata` and
`mdq.rename_metadata` change ONE key and leave every other byte alone (comments, order, quoting, line ends, the
Markdown body). An edit that cannot be made safely raises `MetadataError` and returns nothing. The key property:
setting a new key and removing it again gives back the exact bytes.
"""
from decimal import Decimal
from pathlib import Path

import mdq
import pytest
from hypothesis import given, settings, strategies as st

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]

DOC = """---
# Document properties
title: 'Quarterly report'   # shown in the tab
author: "Ana"
tags: [a, b]
variables:
  price:
    type: number
    unit: USD   # per share
    source:
      kind: http
      url: https://example.invalid/p
      format: json
      select: /price

lang: en
---
# Body

Text {{document.title}}.
"""


def body(text):
    return text.split("\n---\n", 1)[1]


# ---- reading ----

def test_read_front_matter():
    m = mdq.read_metadata(DOC)
    assert m["title"] == "Quarterly report" and m["tags"] == ["a", "b"]
    assert m["variables"]["price"]["source"]["select"] == "/price"


def test_read_none_and_yaml_files():
    assert mdq.read_metadata("# Just text\n") == {}
    assert mdq.read_metadata("a: 1\nb: [x]\n", kind="yaml") == {"a": Decimal("1"), "b": ["x"]}


def test_read_invalid_yaml_is_a_metadata_error():
    with pytest.raises(mdq.MetadataError):
        mdq.read_metadata("---\na: 1\na: 2\n---\n")
    with pytest.raises(mdq.MetadataError):
        mdq.read_metadata("---\na: 1\n")  # never closed


# ---- set ----

def test_set_replaces_in_place_and_keeps_comment_and_quotes():
    out = mdq.set_metadata(DOC, "title", "Annual report")
    assert out == DOC.replace("'Quarterly report'   #", "'Annual report'   #")


def test_set_double_quoted_keeps_double_quotes():
    out = mdq.set_metadata(DOC, "author", "Bo")
    assert out == DOC.replace('author: "Ana"', 'author: "Bo"')


def test_set_nested_existing():
    out = mdq.set_metadata(DOC, ("variables", "price", "unit"), "EUR")
    assert out == DOC.replace("unit: USD   # per share", "unit: EUR   # per share")


def test_set_new_key_goes_after_the_last_key_of_its_mapping():
    out = mdq.set_metadata(DOC, "date", "2026-12-17")
    assert out == DOC.replace("lang: en\n", "lang: en\ndate: 2026-12-17\n")
    out = mdq.set_metadata(DOC, ("variables", "price", "source", "method"), "GET")
    assert out == DOC.replace("      select: /price\n", "      select: /price\n      method: GET\n")


def test_set_creates_missing_parents():
    out = mdq.set_metadata(DOC, ("variables", "qty", "type"), "number")
    assert out == DOC.replace("      select: /price\n", "      select: /price\n  qty:\n    type: number\n")
    assert mdq.read_metadata(out)["variables"]["qty"] == {"type": "number"}


def test_set_on_a_document_without_front_matter_creates_one():
    out = mdq.set_metadata("# Hi\n", "title", "Hi")
    assert out == "---\ntitle: Hi\n---\n# Hi\n"


def test_set_mappings_and_lists():
    out = mdq.set_metadata("x\n", ("variables", "p"), {"type": "number", "source": {"kind": "http", "url": "https://e.invalid/a"}})
    assert out == ("---\nvariables:\n  p:\n    type: number\n    source:\n      kind: http\n"
                   "      url: https://e.invalid/a\n---\nx\n")
    out = mdq.set_metadata("x\n", "keywords", ["one", "two words", "a,b"])
    assert mdq.read_metadata(out)["keywords"] == ["one", "two words", "a,b"]
    out = mdq.set_metadata("x\n", "people", [{"name": "A", "role": "x"}, "plain"])
    assert mdq.read_metadata(out)["people"] == [{"name": "A", "role": "x"}, "plain"]


def test_values_that_look_like_other_types_are_quoted():
    for v in ["true", "null", "1.5", "007", "- x", "a: b", "# no", "", " pad ", "it's", 'say "hi"', "line\nbreak"]:
        out = mdq.set_metadata("x\n", "k", v)
        assert mdq.read_metadata(out)["k"] == v, (v, out)


def test_numbers_booleans_null():
    out = mdq.set_metadata("x\n", "n", 42)
    assert mdq.read_metadata(out)["n"] == Decimal("42")
    out = mdq.set_metadata(out, "d", Decimal("1.50"))
    assert mdq.read_metadata(out)["d"] == Decimal("1.5")
    out = mdq.set_metadata(out, "b", True)
    out = mdq.set_metadata(out, "z", None)
    assert mdq.read_metadata(out) == {"n": Decimal("42"), "d": Decimal("1.5"), "b": True, "z": None}
    with pytest.raises(TypeError):
        mdq.set_metadata("x\n", "f", 1.5)


def test_set_under_an_empty_or_null_parent():
    out = mdq.set_metadata("---\nsources: {}  # none yet\n---\n", ("sources", "s", "kind"), "http")
    assert out == "---\nsources:  # none yet\n  s:\n    kind: http\n---\n"
    out = mdq.set_metadata("---\nsources:\n---\n", ("sources", "s"), "x")
    assert out == "---\nsources:\n  s: x\n---\n"


def test_inside_a_flow_mapping_is_refused():
    t = "---\nsource: {kind: http, url: 'https://e.invalid'}\n---\n"
    with pytest.raises(mdq.MetadataError, match="source"):
        mdq.set_metadata(t, ("source", "kind"), "x")


def test_a_scalar_cannot_hold_keys():
    with pytest.raises(mdq.MetadataError, match="not a mapping"):
        mdq.set_metadata(DOC, ("title", "x"), "y")


def test_crlf_and_bom_are_kept():
    t = "\ufeff---\r\ntitle: A\r\n---\r\nBody\r\n"
    out = mdq.set_metadata(t, "lang", "en")
    assert out == "\ufeff---\r\ntitle: A\r\nlang: en\r\n---\r\nBody\r\n"
    assert mdq.remove_metadata(out, "lang") == t


def test_yaml_files_without_a_final_line_end():
    t = "a: 1\nb: 2"
    assert mdq.set_metadata(t, "b", 3, kind="yaml") == "a: 1\nb: 3"
    assert mdq.set_metadata(t, "c", 3, kind="yaml") == "a: 1\nb: 2\nc: 3"


def test_a_sequence_at_its_keys_indentation_is_one_entry():
    t = "---\nlist:\n- a\n- b\nnext: 1\n---\n"
    assert mdq.set_metadata(t, "list", ["c"]) == "---\nlist: [c]\nnext: 1\n---\n"


def test_block_scalars_are_replaced_whole():
    t = "---\nabstract: |\n  line one\n\n  line two\nlang: en\n---\n"
    assert mdq.set_metadata(t, "abstract", "short") == "---\nabstract: short\nlang: en\n---\n"


# ---- remove ----

def test_remove_keeps_everything_else():
    out = mdq.remove_metadata(DOC, "tags")
    assert out == DOC.replace("tags: [a, b]\n", "")
    out = mdq.remove_metadata(DOC, ("variables", "price", "source"))
    assert "source:" not in out and "unit: USD   # per share\n\nlang: en" in out


def test_remove_last_nested_key_leaves_empty_mapping():
    t = "---\nsources:\n  s: x\nlang: en\n---\n"
    assert mdq.remove_metadata(t, ("sources", "s")) == "---\nsources: {}\nlang: en\n---\n"


def test_remove_last_key_removes_the_front_matter_but_not_comments():
    assert mdq.remove_metadata("---\ntitle: A\n---\nBody\n", "title") == "Body\n"
    assert mdq.remove_metadata("---\n# keep\ntitle: A\n---\nBody\n", "title") == "---\n# keep\n---\nBody\n"


def test_remove_missing_key_is_an_error():
    with pytest.raises(mdq.MetadataError, match="no metadata key `nope`"):
        mdq.remove_metadata(DOC, "nope")
    with pytest.raises(mdq.MetadataError):
        mdq.remove_metadata("Body\n", "title")


# ---- rename ----

def test_rename_in_place():
    out = mdq.rename_metadata(DOC, ("variables", "price"), "share_price")
    assert out == DOC.replace("  price:\n", "  share_price:\n")
    assert mdq.rename_metadata(out, ("variables", "share_price"), "price") == DOC


def test_rename_onto_an_existing_key_is_refused():
    with pytest.raises(mdq.MetadataError, match="already exists"):
        mdq.rename_metadata(DOC, "title", "author")


def test_rename_to_a_key_that_needs_quotes():
    out = mdq.rename_metadata(DOC, "lang", "my lang")
    assert mdq.read_metadata(out)["my lang"] == "en"


# ---- arguments ----

def test_argument_checks():
    with pytest.raises(TypeError):
        mdq.set_metadata(b"x", "k", "v")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        mdq.set_metadata("x", [], "v")
    with pytest.raises(ValueError):
        mdq.set_metadata("x", "k", "v", kind="toml")
    with pytest.raises(mdq.MetadataError):
        mdq.set_metadata("x", "", "v")


def test_body_is_never_touched():
    for key, value in [("title", "T"), (("variables", "x"), {"type": "string"}), ("new", [1, 2])]:
        assert body(mdq.set_metadata(DOC, key, value)) == body(DOC)


# ---- the key property, over every document and metadata file in the repository ----

def _corpus():
    out = []
    for p in sorted(list(ROOT.glob("examples/**/*.md")) + list(ROOT.glob("conformance/**/*.md"))):
        t = p.read_text(encoding="utf-8")
        try:
            mdq.read_metadata(t)
        except mdq.MdqError:
            continue  # broken on purpose
        out.append((p, t, "markdown"))
    for p in sorted(list(ROOT.glob("examples/**/*.yaml")) + list(ROOT.glob("conformance/**/*.yaml"))):
        t = p.read_text(encoding="utf-8")
        try:
            m = mdq.read_metadata(t, kind="yaml")
        except mdq.MdqError:
            continue
        if isinstance(m, dict):
            out.append((p, t, "yaml"))
    return out


CORPUS = _corpus()


def test_corpus_is_not_empty():
    assert len(CORPUS) >= 10


@pytest.mark.parametrize("path,text,kind", CORPUS, ids=[str(p.relative_to(ROOT)) for p, _, _ in CORPUS])
def test_set_then_remove_is_byte_exact(path, text, kind):
    meta = mdq.read_metadata(text, kind=kind)
    out = mdq.set_metadata(text, "zz_added", "value: with colon", kind=kind)
    assert mdq.read_metadata(out, kind=kind) == {**meta, "zz_added": "value: with colon"}
    assert mdq.remove_metadata(out, "zz_added", kind=kind) == text
    for key in meta:
        renamed = mdq.rename_metadata(text, key, "zz_renamed", kind=kind)
        assert mdq.rename_metadata(renamed, "zz_renamed", key, kind=kind) == text


@settings(max_examples=150, deadline=None)
@given(st.text(st.characters(exclude_categories=("Cs",)), max_size=40))
def test_any_string_reads_back(s):
    out = mdq.set_metadata(DOC, "title", s)
    assert mdq.read_metadata(out)["title"] == s
    assert body(out) == body(DOC)


@settings(max_examples=100, deadline=None)
@given(st.from_regex(r"[a-z_][a-z0-9_]{0,8}", fullmatch=True), st.text(max_size=12))
def test_any_new_key_round_trips(key, value):
    meta = mdq.read_metadata(DOC)
    if key in meta:
        return
    out = mdq.set_metadata(DOC, ("variables", key), value)
    assert mdq.read_metadata(out)["variables"][key] == value
    assert mdq.remove_metadata(out, ("variables", key)) == DOC
