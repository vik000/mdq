"""Epic 8 / E8.1l: condition report in the public API (for mdq_reader R26, Conditions and loops).

`mdq.compile(...).conditions` (and `mdq.evaluate(...).conditions`) lists every `:::if` / `:::for` container of the
files compiled, entry first, with its file, opening-fence line, kind, how many times it was evaluated (`reached`) and
what was done: for `if` how many times its body was kept, for `for` how many times its body was repeated (`included`).
A host can then mark hidden parts without evaluating conditions itself. Nothing else about compiling changes.
"""
import mdq
import pytest
from hypothesis import given, settings, strategies as st

pytestmark = pytest.mark.unit

DOC = """---
variables:
  flags:
    public: "true"
    draft: "no"
  items: [a, b, c]
  none: []
---
# T

:::if {var="flags.public" equals="true"}
Public.
:::

:::if {var="flags.draft" equals="yes"}
Draft.

::::if {var="flags.public" equals="true"}
Inner.
::::
:::

:::for {each="items" as="item"}
- {{item}}

::::if {var="item" equals="b"}
B!
::::
:::

:::for {each="none" as="x"}
{{x}}
:::
"""


def _conds(result):
    return [(c.path, c.line, c.kind, c.reached, c.included) for c in result.conditions]


def test_every_if_and_for_reported_in_source_order():
    r = mdq.compile("d.md", mdq.MemoryFS({"d.md": DOC}))
    assert _conds(r) == [
        ("d.md", 11, "if", 1, 1),    # kept
        ("d.md", 15, "if", 1, 0),    # left out
        ("d.md", 18, "if", 0, 0),    # inside the left-out branch: never evaluated
        ("d.md", 23, "for", 1, 3),   # three repetitions
        ("d.md", 26, "if", 3, 1),    # evaluated once per item, kept for "b"
        ("d.md", 31, "for", 1, 0),   # empty list
    ]
    assert isinstance(r.conditions[0], mdq.Condition)


def test_evaluate_reports_the_same():
    fs = mdq.MemoryFS({"d.md": DOC})
    assert _conds(mdq.evaluate("d.md", fs)) == _conds(mdq.compile("d.md", fs))


def test_inputs_change_the_report_and_output_together():
    fs = mdq.MemoryFS({"d.md": DOC})
    r = mdq.compile("d.md", fs, inputs={"flags": {"public": "false", "draft": "yes"}, "items": ["b"]})
    assert _conds(r) == [
        ("d.md", 11, "if", 1, 0),
        ("d.md", 15, "if", 1, 1),
        ("d.md", 18, "if", 1, 0),
        ("d.md", 23, "for", 1, 1),
        ("d.md", 26, "if", 1, 1),
        ("d.md", 31, "for", 1, 0),
    ]
    assert "Public." not in r.markdown and "Draft." in r.markdown and "B!" in r.markdown


def test_no_conditions_no_entries_and_other_containers_ignored():
    text = "# T\n\n:::details {title=\"More\"}\nx\n:::\n"
    r = mdq.compile("d.md", mdq.MemoryFS({"d.md": text}))
    assert r.conditions == ()


def test_lines_count_from_the_file_start_without_front_matter():
    r = mdq.compile("d.md", mdq.MemoryFS({"d.md": "x\n\n:::if {var=\"a\" equals=\"1\"}\ny\n:::\n"}),
                    inputs={"a": "1"})
    assert _conds(r) == [("d.md", 3, "if", 1, 1)]


def test_imported_files_reported_with_their_path():
    """A file transcluded twice is evaluated once (its text is reused), so it is reported once."""
    files = {
        "d.md": "---\nvariables:\n  on: \"y\"\n---\n# T\n\n![[part.md]]\n\n![[part.md]]\n",
        "part.md": "Part\n\n:::if {var=\"on\" equals=\"y\"}\nOn\n:::\n",
    }
    r = mdq.compile("d.md", mdq.MemoryFS(files))
    assert _conds(r) == [("part.md", 3, "if", 1, 1)]


def test_excluded_branch_import_not_read_and_still_reported():
    files = {"d.md": "---\nvariables:\n  on: \"n\"\n---\n:::if {var=\"on\" equals=\"y\"}\n![[secret.md]]\n:::\n"}
    r = mdq.compile("d.md", mdq.MemoryFS(files))  # secret.md does not exist: never read
    assert _conds(r) == [("d.md", 5, "if", 1, 0)]


def test_errors_still_raise():
    with pytest.raises(mdq.UndefinedVariableError):
        mdq.compile("d.md", mdq.MemoryFS({"d.md": ":::if {var=\"nope\" equals=\"1\"}\nx\n:::\n"}))


def test_result_built_with_keywords_keeps_working():
    r = mdq.Result(metadata={}, provenance=(), calc=(), values=(), markdown="x")
    assert r.markdown == "x" and r.conditions == ()


@settings(max_examples=40, deadline=None)
@given(st.lists(st.sampled_from(["a", "b", "c"]), max_size=6), st.sampled_from(["a", "b", "c"]))
def test_report_matches_output(items, wanted):
    """Property: an `if` inside a `for` is kept exactly as many times as its body appears in the output."""
    text = "---\nvariables:\n  w: x\n---\n:::for {each=\"items\" as=\"i\"}\n::::if {var=\"i\" equals=\"" + wanted + \
           "\"}\nHIT\n::::\n:::\n"
    r = mdq.compile("d.md", mdq.MemoryFS({"d.md": text}), inputs={"items": items})
    loop, cond = r.conditions
    assert (loop.reached, loop.included) == (1, len(items))
    assert (cond.reached, cond.included) == (len(items), items.count(wanted))
    assert r.markdown.count("HIT") == items.count(wanted)
