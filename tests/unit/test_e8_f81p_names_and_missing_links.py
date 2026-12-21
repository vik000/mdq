"""Epic 8 / E8.1p: name-only references and missing links kept (for mdq_reader R33, Victor's decision 2026-12-21).

Two host options of `mdq.compile`, both off by default so the spec's default stays as it was:

- `names`: the host's name map. A reference or embed whose file part has no `/` and whose relative path does not
  exist (`[[setup]]`, `[[setup#Intro]]`, `![[setup]]`) reads the file the map gives for the name as written.
  mdq never searches; the relative path always wins; the mapped path is confined like any path.
- `missing_links="keep"`: a `[[reference]]` to a missing file, heading or block becomes a link to the file it
  names (label as written) and is listed in `Result.unresolved` (path, line, column, target, file, missing),
  instead of failing the whole compile. Embeds of missing files still fail.
"""
import pytest

import mdq

pytestmark = pytest.mark.unit

SETUP = "# Setup\n\n## Intro\n\nHello ^p1\n"


def compile_(files, entry="index.md", **kw):
    return mdq.compile(entry, mdq.MemoryFS(files), **kw)


# --- defaults unchanged -------------------------------------------------------------------------------------------

def test_by_default_a_name_only_reference_is_still_missing():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "See [[setup]].\n", "notes/setup.md": SETUP})


def test_by_default_a_missing_file_still_fails():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "See [[gone.md]].\n"})


def test_by_default_a_missing_heading_still_fails():
    with pytest.raises(mdq.UnresolvedReferenceError):
        compile_({"index.md": "See [[a.md#Nope]].\n", "a.md": "# A\n"})


def test_result_unresolved_is_empty_when_all_resolve():
    r = compile_({"index.md": "See [[a.md]].\n", "a.md": "# A\n"}, missing_links="keep")
    assert r.unresolved == ()


# --- names ---------------------------------------------------------------------------------------------------------

def test_a_name_resolves_through_the_map():
    r = compile_({"index.md": "See [[setup]].\n", "notes/setup.md": SETUP}, names={"setup": "notes/setup.md"})
    assert "[setup](notes/setup.md)" in r.markdown


def test_a_name_with_a_heading_and_a_label():
    r = compile_({"index.md": "See [[setup#Intro|the intro]].\n", "notes/setup.md": SETUP},
                 names={"setup": "notes/setup.md"})
    assert "[the intro](notes/setup.md#intro)" in r.markdown


def test_a_name_with_a_block_id():
    r = compile_({"index.md": "See [[setup#^p1]].\n", "notes/setup.md": SETUP}, names={"setup": "notes/setup.md"})
    assert "(notes/setup.md#p1)" in r.markdown


def test_a_name_from_a_subfolder_links_relative_to_the_entry():
    r = compile_({"a/index.md": "See [[setup]].\n", "notes/setup.md": SETUP}, entry="a/index.md",
                 names={"setup": "notes/setup.md"})
    assert "(../notes/setup.md)" in r.markdown


def test_the_relative_path_wins_over_the_map():
    r = compile_({"index.md": "See [[setup.md]].\n", "setup.md": "# Here\n", "notes/setup.md": SETUP},
                 names={"setup.md": "notes/setup.md"})
    assert "(setup.md)" in r.markdown and "notes/" not in r.markdown


def test_a_name_is_matched_exactly_as_written():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "See [[Setup]].\n", "notes/setup.md": SETUP}, names={"setup": "notes/setup.md"})


def test_a_reference_with_a_folder_is_not_looked_up():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "See [[x/setup]].\n", "notes/setup.md": SETUP}, names={"x/setup": "notes/setup.md"})


def test_a_mapped_path_cannot_leave_the_root():
    with pytest.raises(mdq.SecurityDeniedError):
        compile_({"index.md": "See [[setup]].\n"}, names={"setup": "../outside.md"})


def test_a_mapped_path_that_does_not_exist_is_missing():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "See [[setup]].\n"}, names={"setup": "notes/setup.md"})


def test_a_name_only_embed_uses_the_map():
    r = compile_({"index.md": "# I\n\n![[setup#Intro]]\n", "notes/setup.md": SETUP},
                 names={"setup": "notes/setup.md"})
    assert "## Intro" in r.markdown and "Hello" in r.markdown


def test_a_name_only_embed_of_a_package_reads_its_page():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", "format: mdq\nversion: '0.1'\nentrypoint: page.md\nfeatures: [core, package]\n")
        z.writestr("page.md", "# Packed\n\npacked text\n")
    r = compile_({"index.md": "# I\n\n![[report]]\n", "docs/report.mdq": buf.getvalue()},
                 names={"report": "docs/report.mdq"})
    assert "packed text" in r.markdown


def test_names_must_be_strings():
    with pytest.raises(TypeError):
        compile_({"index.md": "x\n"}, names={"a": 1})


# --- missing links kept --------------------------------------------------------------------------------------------

def test_a_missing_file_is_kept_as_a_link_and_reported():
    r = compile_({"index.md": "# I\n\nSee [[gone.md]] now.\n"}, missing_links="keep")
    assert "See [gone.md](gone.md) now." in r.markdown
    assert r.unresolved == (mdq.UnresolvedLink("index.md", 3, 5, "gone.md", "gone.md", "file"),)


def test_a_missing_name_keeps_its_relative_place():
    r = compile_({"notes/index.md": "See [[idea]].\n"}, entry="notes/index.md", missing_links="keep",
                 names={"other": "x.md"})
    assert "[idea](idea)" in r.markdown
    assert r.unresolved[0].file == "notes/idea"


def test_a_missing_heading_links_to_the_file():
    r = compile_({"index.md": "See [[a.md#Nope]].\n", "a.md": "# A\n"}, missing_links="keep")
    assert "[a.md#Nope](a.md)" in r.markdown
    assert r.unresolved[0].missing == "heading" and r.unresolved[0].file == "a.md"


def test_a_missing_block_is_reported_as_a_block():
    r = compile_({"index.md": "See [[a.md#^zz]].\n", "a.md": "# A\n"}, missing_links="keep")
    assert r.unresolved[0].missing == "block"


def test_the_label_is_kept():
    r = compile_({"index.md": "See [[gone.md|later]].\n"}, missing_links="keep")
    assert "[later](gone.md)" in r.markdown
    assert r.unresolved[0].target == "gone.md"


def test_several_missing_links_are_all_reported_in_order():
    r = compile_({"index.md": "[[a.md]] and [[b.md]]\n\n[[c.md#X]]\n", "c.md": "# C\n"}, missing_links="keep")
    assert [(u.target, u.line, u.column) for u in r.unresolved] == [("a.md", 1, 1), ("b.md", 1, 14), ("c.md#X", 3, 1)]


def test_resolved_links_still_work_beside_missing_ones():
    r = compile_({"index.md": "[[a.md]] and [[gone.md]]\n", "a.md": "# A\n"}, missing_links="keep")
    assert "[a.md](a.md)" in r.markdown and "[gone.md](gone.md)" in r.markdown and len(r.unresolved) == 1


def test_a_missing_link_inside_an_embedded_page_is_reported_there():
    r = compile_({"index.md": "# I\n\n![[p.md]]\n", "p.md": "Go [[gone.md]].\n"}, missing_links="keep")
    assert r.unresolved[0].path == "p.md" and r.unresolved[0].line == 1


def test_an_embed_of_a_missing_file_still_fails():
    with pytest.raises(mdq.MissingImportError):
        compile_({"index.md": "![[gone.md]]\n"}, missing_links="keep")


def test_a_reference_leaving_the_root_still_fails():
    with pytest.raises(mdq.SecurityDeniedError):
        compile_({"index.md": "See [[../x.md]].\n"}, missing_links="keep")


def test_missing_links_must_be_error_or_keep():
    with pytest.raises(ValueError):
        compile_({"index.md": "x\n"}, missing_links="ignore")


def test_both_options_together():
    r = compile_({"index.md": "[[setup]] and [[idea]]\n", "notes/setup.md": SETUP},
                 names={"setup": "notes/setup.md"}, missing_links="keep")
    assert "(notes/setup.md)" in r.markdown and [u.target for u in r.unresolved] == ["idea"]


# --- evaluate takes the same options ---------------------------------------------------------------------------------

def test_evaluate_keeps_missing_links_too():
    ev = mdq.evaluate("index.md", mdq.MemoryFS({"index.md": "See [[gone.md]].\n\n```calc\nx = 2\n```\n"}),
                      missing_links="keep")
    assert [v.name for b in ev.calc for v in b.results] == ["x"]


def test_evaluate_uses_the_name_map():
    files = {"index.md": "![[setup]]\n", "notes/setup.md": "```calc\ny = 3\n```\n"}
    ev = mdq.evaluate("index.md", mdq.MemoryFS(files), names={"setup": "notes/setup.md"})
    assert [v.name for b in ev.calc for v in b.results] == ["y"]


def test_evaluate_by_default_still_fails_on_a_missing_link():
    with pytest.raises(mdq.MissingImportError):
        mdq.evaluate("index.md", mdq.MemoryFS({"index.md": "See [[gone.md]].\n"}))
