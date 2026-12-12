"""Epic 5 / E5.5 (F10, F23): export profile `rich` (spec section 9 step 6: "fallbacks for the selected
export profile"). G41b.

`rich` is for hosts that render MDQ's rich constructs themselves (the reader app). It is `gfm` without the
rich-construct fallbacks: `:::details`, `:::columns`/`::::column`, optional generic containers,
`> [!TYPE]` callouts, `==highlights==` and `$` maths stay as written. Everything else is unchanged: the same
validation errors, citations resolved with their bibliography, footnote check, TOC; `:::if`/`:::for`,
variables and imports are evaluated by `compile` before export, as for every profile.
"""
import pytest

import mdq
from mdq import _internal as mi

pytestmark = pytest.mark.unit

ex = mi.export_markdown
BIB = [("bibtex", "@misc{k, author={Q, R}, title={T}, year=2000}\n")]

RICH = """# Title

> [!NOTE]
> a ==hi== $x^2$

:::details {title="More"}
see [@k]

::::columns
:::::column
left
:::::
:::::column
right
:::::
::::
:::

:::acme.chart {kind="bar" optional="true"}
body
:::

$$
x
$$
"""


def test_rich_keeps_constructs_as_written():
    out = ex(RICH, "rich", BIB)
    for kept in ("> [!NOTE]", "==hi==", "$x^2$", ':::details {title="More"}', "::::columns", ":::::column",
                 ':::acme.chart {kind="bar" optional="true"}', "$$\nx\n$$"):
        assert kept in out, kept


def test_rich_still_resolves_citations_and_bibliography():
    out = ex(RICH, "rich", BIB)
    assert "[@k]" not in out
    assert "(Q 2000)" in out
    assert "## References" in out


def test_rich_differs_from_gfm_only_in_rich_constructs():
    gfm = ex(RICH, "gfm", BIB)
    assert "[!NOTE]" not in gfm and "**Note**" in gfm
    assert "==" not in gfm and ":::" not in gfm


def test_plain_markdown_is_identical_in_every_profile():
    src = "# A\n\nSome *text* and [a link](x.md).\n\n- one\n- two\n"
    assert ex(src, "rich") == ex(src, "gfm") == src


def test_rich_is_idempotent():
    once = ex(RICH, "rich", BIB)
    assert ex(once, "rich", BIB) == once


@pytest.mark.parametrize("src,needle", [
    ("> [!BOGUS]\n> x\n", "unknown callout type"),
    (":::widget\nx\n:::\n", "has no handler"),
    (":::if {var=\"a\" equals=\"b\"}\nx\n:::\n", "unevaluated container"),
    ("Hello {{name}}\n", "unevaluated variable"),
    ("![[other.md]]\n", "unexpanded import"),
])
def test_rich_keeps_every_validation_error(src, needle):
    with pytest.raises(mdq.MdqError) as e:
        ex(src, "rich")
    assert e.value.code == "MDQ_UNSUPPORTED_FEATURE"
    assert needle in str(e.value)


def test_rich_does_not_reject_highlights_next_to_emphasis():
    # gfm/commonmark refuse to remove `==` when that changes how `*` is read; rich removes nothing
    src = "==*a==*\n"
    with pytest.raises(mdq.MdqError):
        ex(src, "gfm")
    assert ex(src, "rich") == src


def test_toc_in_rich_lists_document_headings_not_details_titles():
    src = "[[toc]]\n\n# A\n\n:::details {title=\"Hidden\"}\nx\n:::\n"
    out = ex(src, "rich")
    assert "[A](#a)" in out
    assert "Hidden](#" not in out


def test_unknown_profile_message_names_rich():
    with pytest.raises(ValueError, match="'rich'"):
        ex("x\n", "html")


def test_compile_with_rich_profile_evaluates_conditions_and_loops():
    fs = mdq.MemoryFS({
        "main.md": (
            "---\nmdq: \"0.1\"\nvariables:\n  flags: {public: \"true\"}\n  items: [a, b]\n---\n"
            ":::if {var=\"flags.public\" equals=\"true\"}\n> [!TIP]\n> ==shown==\n:::\n\n"
            ":::for {each=\"items\" as=\"item\"}\n- {{item}}\n:::\n\n"
            ":::details {title=\"T\"}\nbody\n:::\n"
        ),
    })
    out = mdq.compile("main.md", fs, profile="rich").markdown
    assert "> [!TIP]\n> ==shown==" in out
    assert "- a" in out and "- b" in out
    assert ":::if" not in out and ":::for" not in out
    assert ':::details {title="T"}\nbody\n:::' in out


def test_compile_rich_rejects_unknown_profile():
    with pytest.raises(ValueError, match="'rich'"):
        mdq.compile("m.md", mdq.MemoryFS({"m.md": "x\n"}), profile="html")
