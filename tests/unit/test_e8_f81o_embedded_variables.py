"""Epic 8 / E8.1o: an embedded page brings its own variables (for mdq_reader R30.9, Victor's decision 2026-12-21).

`![[page.md]]` (or a package's page) where the page declares plain values under `variables:` in its own
frontmatter: those values fill in the names the document does not define, inside that page only. The document's
values win (a page can be used as a template). Declared variables of the page (`type:`/`source:`) are not brought
along: only the document resolves declarations. Before E8.1o the page's frontmatter was dropped entirely and
`{{name}}` was MDQ_UNDEFINED_VARIABLE.
"""
import io
import zipfile

import pytest

import mdq

pytestmark = pytest.mark.unit

PAGE = "---\nvariables:\n  smell: kiwi\n---\nsmells like {{smell}}\n"


def md(files, entry="index.md"):
    return mdq.compile(entry, mdq.MemoryFS(files)).markdown


def test_an_embedded_page_uses_its_own_value():
    assert "smells like kiwi" in md({"index.md": "# I\n\n![[p.md]]\n", "p.md": PAGE})


def test_the_document_value_wins():
    out = md({"index.md": "---\nvariables:\n  smell: rose\n---\n# I\n\n![[p.md]]\n", "p.md": PAGE})
    assert "smells like rose" in out and "kiwi" not in out


def test_the_value_stays_inside_the_page():
    with pytest.raises(mdq.UndefinedVariableError):
        md({"index.md": "# I\n\n![[p.md]]\n\n{{smell}}\n", "p.md": PAGE})


def test_two_pages_keep_their_own_values():
    out = md({"index.md": "![[a.md]]\n\n![[b.md]]\n", "a.md": PAGE,
              "b.md": PAGE.replace("kiwi", "mint")})
    assert "smells like kiwi" in out and "smells like mint" in out


def test_conditions_and_loops_see_the_page_values():
    page = "---\nvariables:\n  plan: pro\n  items: [a, b]\n---\n:::if {var=\"plan\" equals=\"pro\"}\nPro only.\n:::\n\n:::for {each=\"items\" as=\"i\"}\n- {{i}}\n:::\n"
    out = md({"index.md": "![[p.md]]\n", "p.md": page})
    assert "Pro only." in out and "- a" in out and "- b" in out


def test_a_namespace_mapping():
    page = "---\nvariables:\n  shop:\n    name: Kiwi Ltd\n---\nAt {{shop.name}}.\n"
    assert "At Kiwi Ltd." in md({"index.md": "![[p.md]]\n", "p.md": page})


def test_a_package_page_uses_its_own_value():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", "format: mdq\nversion: '0.1'\nentrypoint: document.md\nfeatures: [core, package]\n")
        z.writestr("document.md", "---\ntitle: fartone\nvariables:\n  smell: kiwi\ninputs:\n  smell: string\n---\n# fartone\n\nsmells like {{smell}} in here\n")
    assert "smells like kiwi in here" in md({"index.md": "![[fartone.mdq]]\n", "fartone.mdq": buf.getvalue()})


def test_a_declared_variable_of_the_page_is_not_brought_along():
    page = "---\nvariables:\n  price:\n    type: number\n---\nCosts {{price}}.\n"
    with pytest.raises(mdq.UndefinedVariableError):
        md({"index.md": "![[p.md]]\n", "p.md": page})


def test_a_reserved_name_in_the_page_fails_naming_it():
    page = "---\nvariables:\n  calc: 1\n---\nx\n"
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "![[p.md]]\n", "p.md": page})
    assert e.value.path == "p.md" and "reserved" in str(e.value)


def test_variables_must_be_a_mapping_in_the_page():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "![[p.md]]\n", "p.md": "---\nvariables: 3\n---\nx\n"})
    assert e.value.path == "p.md"


def test_a_page_without_variables_is_unchanged():
    assert "Hello." in md({"index.md": "![[p.md]]\n", "p.md": "---\ntitle: P\n---\nHello.\n"})
