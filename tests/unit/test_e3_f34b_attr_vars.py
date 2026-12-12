"""Epic 3 / E3.4b: variables in container attribute values (G31a, revises G31).

`container_eval` (and so `compile`) fills in `{{name}}` references inside the attribute values
of every kept container (`details`, `column`, `vendor.x`, ...); `if`/`for` attributes are
unchanged (they hold names, not text). Attribute values are data, not Markdown: the variable's
text is inserted as is (no Markdown escaping), then `"` and `\\` are re-escaped for the
attribute. An opener without references stays byte-identical; one with references is rewritten
as `{k="v" k2="v2"}`, keeping everything before `{` and after `}`.

Rejected: undefined (MDQ_UNDEFINED_VARIABLE), malformed `{{` (MDQ_INVALID_SYNTAX: attribute
values have no `\\{{` escape), list/map (MDQ_UNSUPPORTED_FEATURE), a calc result in `compile`
(MDQ_UNSUPPORTED_FEATURE, OPEN), a value with control characters (MDQ_INVALID_SYNTAX) or with
`{{` (MDQ_UNSUPPORTED_FEATURE). Errors point at the container line and its `{`.

`attr_interpolate(value, variables, line=1, column=1)` exposes the per-value step.
"""
from decimal import Decimal as D

import pytest
from hypothesis import given, strategies as st

import mdq
from mdq import _internal as mi

pytestmark = pytest.mark.unit

ev = mi.container_eval
ai = mi.attr_interpolate


def run(src, **v):
    return ev(src, v)


def compile_doc(doc, profile="commonmark"):
    return mdq.compile("a.md", {"a.md": doc}, profile=profile).markdown


DOC = '---\nmdq: "0.1"\nvariables:\n  x: Hello\n---\n# T\n\n:::details {title="{{x}}"}\nbody\n:::\n'


# ---------------------------------------------------------------- the reported bug
@pytest.mark.parametrize("profile, expected", [
    ("commonmark", "# T\n\n## Hello\n\nbody\n"),
    ("gfm", "# T\n\n## Hello\n\nbody\n"),
    ("rich", '# T\n\n:::details {title="Hello"}\nbody\n:::\n'),
])
def test_details_title_variable_compiles(profile, expected):
    assert compile_doc(DOC, profile) == expected


def test_document_namespace_in_title():
    doc = '---\nmdq: "0.1"\ntitle: Report\n---\n:::details {title="About {{document.title}}"}\nx\n:::\n'
    assert compile_doc(doc, "rich") == ':::details {title="About Report"}\nx\n:::\n'


# ---------------------------------------------------------------- container_eval
def test_generic_container_attribute():
    assert run(':::vendor.x {k="{{a}}"}\nbody\n:::\n', a=1) == ':::vendor.x {k="1"}\nbody\n:::\n'


def test_several_references_and_attributes():
    src = ':::vendor.x {a="{{p}}-{{ q }}"  b="plain" c="{{p}}"}\n:::\n'
    assert run(src, p="P", q=D("2.50")) == ':::vendor.x {a="P-2.5" b="plain" c="P"}\n:::\n'


def test_opener_without_references_is_byte_identical():
    src = ':::  vendor.x   {k="a \\" b"   j="{"}  \r\nbody\n:::\n'
    assert run(src) == src


def test_text_around_the_list_is_kept():
    src = '::::  details\t{title="{{a}}"}  \r\nb\n::::\n'
    assert run(src, a="v") == '::::  details\t{title="v"}  \r\nb\n::::\n'


def test_value_is_not_markdown_escaped_but_quote_escaped():
    out = run(':::details {title="{{a}}"}\n:::\n', a='say "hi" *x* \\ [y]')
    assert out == ':::details {title="say \\"hi\\" *x* \\\\ [y]"}\n:::\n'
    # It parses back to the variable's text.
    assert mi.container_parse(out)[0]["attrs"] == {"title": 'say "hi" *x* \\ [y]'}


def test_details_fallback_escapes_the_title():
    doc = '---\nmdq: "0.1"\nvariables:\n  x: "*a*"\n---\n:::details {title="{{x}}"}\nb\n:::\n'
    assert compile_doc(doc) == "## \\*a\\*\n\nb\n"


@pytest.mark.parametrize("value, text", [(True, "true"), (False, "false"), (None, ""), (D("1.50"), "1.5"), (7, "7")])
def test_scalars_use_canonical_text(value, text):
    assert run(':::x {k="[{{a}}]"}\n:::\n', a=value) == f':::x {{k="[{text}]"}}\n:::\n'


def test_loop_variable_in_attribute():
    src = ':::for {each="xs" as="i"}\n::::details {title="Item {{i}}"}\n{{i}}\n::::\n:::\n'
    assert run(src, xs=[1, 2]) == (':::details {title="Item 1"}\n1\n:::\n'
                                   ':::details {title="Item 2"}\n2\n:::\n').replace(":::", "::::")


def test_nested_container_attribute():
    src = ':::columns\n::::column {w="{{w}}"}\nA\n::::\n:::\n'
    assert run(src, w="50%") == ':::columns\n::::column {w="50%"}\nA\n::::\n:::\n'


def test_excluded_branch_attributes_are_not_evaluated():
    src = ':::if {var="a" equals="no"}\n::::details {title="{{nope}} {{ bad"}\n::::\n:::\n'
    assert run(src, a="yes") == ""


def test_if_for_attributes_unchanged():
    # `var` holds a name, not text: `{{a}}` there is still a bad name.
    with pytest.raises(mdq.MdqError) as e:
        run(':::if {var="{{a}}" equals="x"}\n:::\n', a="x")
    assert e.value.code == "MDQ_INVALID_SYNTAX"


# ---------------------------------------------------------------- errors
def test_undefined_variable_points_at_the_attribute_list(assert_mdq_error):
    with assert_mdq_error("MDQ_UNDEFINED_VARIABLE", line=2, column=12):
        run('x\n:::details {title="{{nope}}"}\n:::\n')


@pytest.mark.parametrize("value", ["{{", "{{}}", "{{ 1a }}", "{{a", "{{a.}}", "{{a b}}", "a {{a}"])
def test_malformed_reference(value, assert_mdq_error):
    with assert_mdq_error("MDQ_INVALID_SYNTAX"):
        run(f':::x {{k="{value}"}}\n:::\n', a="v")


@pytest.mark.parametrize("value", [[1], {"b": 1}])
def test_collections_rejected(value, assert_mdq_error):
    with assert_mdq_error("MDQ_UNSUPPORTED_FEATURE"):
        run(':::x {k="{{a}}"}\n:::\n', a=value)


@pytest.mark.parametrize("value", ["a\nb", "a\rb", "a\x00b", "a\x7fb"])
def test_control_characters_rejected(value, assert_mdq_error):
    with assert_mdq_error("MDQ_INVALID_SYNTAX"):
        run(':::x {k="{{a}}"}\n:::\n', a=value)


def test_tab_allowed():
    assert run(':::x {k="{{a}}"}\n:::\n', a="a\tb") == ':::x {k="a\tb"}\n:::\n'


def test_value_with_braces_rejected(assert_mdq_error):
    with assert_mdq_error("MDQ_UNSUPPORTED_FEATURE"):
        run(':::x {k="{{a}}"}\n:::\n', a="{{b}}")
    assert run(':::x {k="{{a}}"}\n:::\n', a="{b} }}") == ':::x {k="{b} }}"}\n:::\n'


def test_calc_result_in_attribute_rejected_in_compile(assert_mdq_error):
    # OPEN (G31a): calc results exist only after the calc blocks run.
    doc = ('---\nmdq: "0.1"\n---\n```calc\nn = 2\n```\n\n'
           ':::details {title="{{calc.n}}"}\nb\n:::\n')
    with assert_mdq_error("MDQ_UNSUPPORTED_FEATURE"):
        mdq.compile("a.md", {"a.md": doc})


def test_compile_error_location(assert_mdq_error):
    doc = '---\nmdq: "0.1"\n---\ntext\n\n:::details {title="{{nope}}"}\nb\n:::\n'
    with assert_mdq_error("MDQ_UNDEFINED_VARIABLE", line=6):
        mdq.compile("a.md", {"a.md": doc})


# ---------------------------------------------------------------- attr_interpolate
def test_attr_interpolate_basics(assert_mdq_error):
    assert ai("a {{x}} b", {"x": "*"}) == "a * b"
    assert ai("no refs {", {}) == "no refs {"
    with assert_mdq_error("MDQ_UNDEFINED_VARIABLE", line=4, column=9):
        ai("{{y}}", {}, 4, 9)
    with pytest.raises(TypeError):
        ai("x", [])


@given(st.text(alphabet=st.characters(min_codepoint=0x20, blacklist_characters="{\x7f"), max_size=40))
def test_round_trip_through_the_opener(s):
    out = run(':::x {k="{{a}}"}\n:::\n', a=s)
    assert mi.container_parse(out)[0]["attrs"] == {"k": s}
