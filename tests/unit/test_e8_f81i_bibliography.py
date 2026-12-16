"""Epic 8 / E8.1i: a document's bibliography entries in the public API (for mdq_reader R17, the citation picker).

`mdq.bibliography(entry, fs) -> tuple[BibEntry, ...]`: the entries of every bibliography the document declares
(`bibliography:` in any metadata layer or a package manifest), in file order then entry order. Offline: only the
files are read. Errors are the ones compiling a citation would raise (missing file, wrong extension, malformed
bibliography, a key defined twice). `label` is what a citation shows before its year.
"""
import io
import zipfile

import mdq
import pytest

pytestmark = pytest.mark.unit

BIB = ("@article{knuth84, author={Knuth, Donald}, title={Literate Programming}, year={1984}, journal={Comp J}}\n"
       "@book{gang, author={Gamma, Erich and Helm, Richard and Johnson, Ralph and Vlissides, John},"
       " title={Design Patterns}, year={1994}}\n")
CSL = ('[{"id":"doe","type":"book","title":"T","author":[{"family":"Doe","given":"J"},{"family":"Roe","given":"R"}],'
       '"issued":{"date-parts":[[2020]]}}]')


def test_no_bibliography_is_empty():
    assert mdq.bibliography("d.md", {"d.md": "Text [@x].\n"}) == ()


def test_bibtex_entries_in_order():
    got = mdq.bibliography("d.md", {"d.md": "---\nbibliography: refs.bib\n---\nx\n", "refs.bib": BIB})
    assert [e.key for e in got] == ["knuth84", "gang"]
    k = got[0]
    assert isinstance(k, mdq.BibEntry)
    assert (k.type, k.year, k.title, k.container) == ("article", "1984", "Literate Programming", "Comp J")
    assert k.authors == (("Knuth", "Donald"),) and k.et_al is False and k.label == "Knuth"
    assert got[1].label.startswith("Gamma") and len(got[1].authors) == 4


def test_label_matches_what_a_citation_shows():
    files = {"d.md": "---\nbibliography: [refs.bib, csl.json]\n---\n[@gang] [@doe]\n", "refs.bib": BIB, "csl.json": CSL}
    out = mdq.compile("d.md", files).markdown
    for e in mdq.bibliography("d.md", files):
        if e.key in ("gang", "doe"):
            assert f"({e.label} {e.year})" in out


def test_several_files_and_layers_in_order():
    files = {"x/.mdq.yaml": "bibliography: ./refs.bib\n", "x/d.md": "---\nbibliography: [../c/csl.json]\n---\nx\n",
             "x/refs.bib": BIB, "c/csl.json": CSL}
    # Frontmatter wins over the directory layer: one `bibliography:` value, like compile.
    assert [e.key for e in mdq.bibliography("x/d.md", files)] == ["doe"]
    files = {"x/.mdq.yaml": "bibliography: [refs.bib, csl.json]\n", "x/d.md": "x\n", "x/refs.bib": BIB,
             "x/csl.json": CSL}
    got = mdq.bibliography("x/d.md", files)
    assert [e.key for e in got] == ["knuth84", "gang", "doe"]
    assert got[2].authors == (("Doe", "J"), ("Roe", "R")) and got[2].year == "2020"


def test_directory_fs(tmp_path):
    (tmp_path / "d.md").write_text("---\nbibliography: refs.bib\n---\nx\n")
    (tmp_path / "refs.bib").write_text(BIB)
    assert [e.key for e in mdq.bibliography("d.md", mdq.DirectoryFS(tmp_path))] == ["knuth84", "gang"]


def test_package_manifest_bibliography():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", "format: mdq\nversion: '0.1'\nentrypoint: d.md\nfeatures: [core, package]\nbibliography: refs.bib\n")
        z.writestr("d.md", "[@knuth84]\n")
        z.writestr("refs.bib", BIB)
    pkg = mdq.PackageFS(buf.getvalue())
    assert [e.key for e in mdq.bibliography(pkg)] == ["knuth84", "gang"]
    assert "(Knuth 1984)" in mdq.compile(pkg).markdown


def test_errors_are_the_compile_errors(assert_mdq_error):
    with assert_mdq_error("MDQ_MISSING_IMPORT", path="d.md"):
        mdq.bibliography("d.md", {"d.md": "---\nbibliography: nope.bib\n---\nx\n"})
    with assert_mdq_error("MDQ_UNSUPPORTED_FEATURE", path="d.md"):
        mdq.bibliography("d.md", {"d.md": "---\nbibliography: r.ris\n---\nx\n", "r.ris": "x"})
    with assert_mdq_error("MDQ_METADATA_ERROR", path="d.md"):
        mdq.bibliography("d.md", {"d.md": "---\nbibliography: {a: 1}\n---\nx\n"})
    with pytest.raises(mdq.MdqError) as e:
        mdq.bibliography("d.md", {"d.md": "---\nbibliography: r.bib\n---\nx\n", "r.bib": "@article{broken"})
    assert e.value.path == "r.bib"


def test_duplicate_key_is_refused_like_compile(assert_mdq_error):
    files = {"d.md": "---\nbibliography: [a.bib, b.bib]\n---\n[@knuth84]\n", "a.bib": BIB, "b.bib": BIB}
    with assert_mdq_error("MDQ_DUPLICATE_ID"):
        mdq.compile("d.md", files)
    with assert_mdq_error("MDQ_DUPLICATE_ID"):
        mdq.bibliography("d.md", files)


def test_only_declared_files_are_read():
    reads = []

    class FS:
        def read(self, path):
            reads.append(path)
            return {"d.md": "---\nbibliography: refs.bib\n---\n![[other.md]]\n", "refs.bib": BIB}.get(path)

    mdq.bibliography("d.md", FS())
    assert "other.md" not in reads and "refs.bib" in reads


def test_is_exported():
    assert "bibliography" in mdq.__all__ and "BibEntry" in mdq.__all__
