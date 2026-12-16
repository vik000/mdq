"""Epic 8 / E8.1h: the block outline of one source file in the public API (for mdq_reader R15, the block editor).

`mdq.outline(text) -> tuple[Block, ...]`: the front matter, the `:::` containers and the leaf blocks (paragraph,
heading, code, HTML, thematic break) of a file, in order, each with 1-based lines, code point offsets and, for
paragraphs and headings, the inline text segments without container prefixes. Nothing is evaluated. The parts come
from the parsers the compiler already uses (front matter split, container parse, CommonMark block structure), so a
host can edit a document block by block without parsing MDQ itself.
"""
import mdq
import pytest

pytestmark = pytest.mark.unit

DOC = """---
title: Notes
---
# Hello {{document.title}}

A paragraph
on two lines.

:::columns
::::column
- first
- second
::::
:::

> quoted

```calc
x = 1
```

---
"""


def kinds(text):
    return [(b.kind, b.start_line, b.end_line) for b in mdq.outline(text)]


def test_public_names():
    assert "outline" in mdq.__all__ and "Block" in mdq.__all__


def test_blocks_lines_and_kinds():
    assert kinds(DOC) == [
        ("front_matter", 1, 3), ("heading", 4, 4), ("paragraph", 6, 7), ("container", 9, 14), ("container", 10, 13),
        ("paragraph", 11, 11), ("paragraph", 12, 12), ("paragraph", 16, 16), ("code_fence", 18, 20), ("hr", 22, 22)]


def test_offsets_slice_the_lines_exactly():
    lines = DOC.split("\n")
    for b in mdq.outline(DOC):
        assert DOC[b.start:b.end] == "\n".join(lines[b.start_line - 1:b.end_line])


def test_segments_are_the_inline_text():
    blocks = mdq.outline(DOC)
    texts = [[DOC[a:e] for a, e in b.segments] for b in blocks]
    assert texts[1] == ["Hello {{document.title}}"]
    assert texts[2] == ["A paragraph", "on two lines."]
    assert texts[5] == ["first"] and texts[7] == ["quoted"]  # no list marker, no `> `
    assert texts[8] == [] and texts[0] == []  # code and front matter have none


def test_containers_and_parents():
    blocks = mdq.outline(DOC)
    outer, inner = blocks[3], blocks[4]
    assert (outer.name, inner.name) == ("columns", "column")
    assert outer.parent is None and inner.parent == 3
    assert blocks[5].parent == 4 and blocks[6].parent == 4
    assert blocks[7].parent is None  # after the container closed


def test_container_attributes():
    (c, p) = mdq.outline(':::callout{type="warning" title="Careful"}\nText.\n:::\n')
    assert c.attrs == (("type", "warning"), ("title", "Careful")) and p.parent == 0


def test_a_fence_ends_the_paragraph_before_it():
    text = "Text\n:::note\nInside\n:::\n"
    assert kinds(text) == [("paragraph", 1, 1), ("container", 2, 4), ("paragraph", 3, 3)]


def test_colons_inside_code_are_not_containers():
    text = "```\n:::note\n```\n"
    assert kinds(text) == [("code_fence", 1, 3)]


def test_no_front_matter_and_empty_text():
    assert kinds("Just text\n") == [("paragraph", 1, 1)]
    assert mdq.outline("") == ()
    assert mdq.outline("\n\n") == ()


def test_offsets_count_code_points_and_line_endings():
    text = "﻿---\na: 1\n---\n# Café \U0001F600\r\n\r\nNext\r\n"
    blocks = mdq.outline(text)
    assert [b.kind for b in blocks] == ["front_matter", "heading", "paragraph"]
    head = blocks[1]
    assert text[head.start:head.end] == "# Café \U0001F600"  # CR not included
    assert [text[a:e] for a, e in head.segments] == ["Café \U0001F600"]
    assert text[blocks[2].start:blocks[2].end] == "Next"


def test_replacing_one_block_leaves_the_rest_alone():
    blocks = mdq.outline(DOC)
    b = blocks[2]
    changed = DOC[:b.start] + "New text." + DOC[b.end:]
    after = mdq.outline(changed)
    assert [x.kind for x in after] == [x.kind for x in blocks]
    assert changed[after[2].start:after[2].end] == "New text."


def test_an_unclosed_container_is_an_error_with_its_line():
    with pytest.raises(mdq.MdqError) as e:
        mdq.outline("# A\n\n:::note\ntext\n")
    assert "3" in str(e.value) or getattr(e.value, "line", None) == 3


def test_only_text_is_accepted():
    with pytest.raises(TypeError):
        mdq.outline(b"# bytes")  # type: ignore[arg-type]


def test_too_large_input_is_refused():
    with pytest.raises(mdq.ResourceLimitError):
        mdq.outline("a" * (16 * 1024 * 1024 + 1))


def test_internal_hook():
    from mdq import _internal
    (b,) = _internal.outline("# T\n")
    assert b["kind"] == "heading" and b["first_line"] == 0 and b["end_line"] == 1
