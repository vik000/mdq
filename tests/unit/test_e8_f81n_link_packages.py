"""Epic 8 / E8.1n: a reference to a package (for mdq_reader R30.8, Victor's decision 2026-12-21).

`[[report.mdq]]`, `[[report.mdq#Heading]]` and `[[report.mdq#^id]]` where `report.mdq` is a package (a ZIP
archive) point at the package's page: headings and block IDs are looked up in its entrypoint member, never in
the archive's bytes (which are not UTF-8: before E8.1n this was MDQ_INVALID_SYNTAX "malformed UTF-8"). The link
goes to the package itself (`report.mdq`, `report.mdq#results`), the file a reader opens as that page. A plain
text `.mdq` is read as text, as before; an encrypted `.mdq.age` package is MDQ_SECURITY_DENIED.
"""
import io
import zipfile

import pytest

import mdq

pytestmark = pytest.mark.unit

MANIFEST = "format: mdq\nversion: '0.1'\nentrypoint: document.md\nfeatures: [core, package]\n"
PAGE = "# Report\n\nIntro.\n\n## Results\n\nThe numbers. ^nums\n"


def zpkg(page=PAGE, manifest=MANIFEST):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.yaml", manifest)
        z.writestr("document.md", page)
    return buf.getvalue()


def md(files, entry="index.md"):
    return mdq.compile(entry, mdq.MemoryFS(files)).markdown


def test_a_link_to_a_package_links_the_package():
    out = md({"index.md": "See [[report.mdq]].\n", "report.mdq": zpkg()})
    assert "[report.mdq](report.mdq)" in out


def test_a_heading_in_a_package():
    out = md({"index.md": "See [[report.mdq#Results]].\n", "report.mdq": zpkg()})
    assert "[Results](report.mdq#results)" in out


def test_a_block_in_a_package():
    out = md({"index.md": "See [[report.mdq#^nums]].\n", "report.mdq": zpkg()})
    assert "(report.mdq#nums)" in out


def test_a_missing_heading_in_a_package_is_unresolved():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "See [[report.mdq#Nowhere]].\n", "report.mdq": zpkg()})
    assert e.value.code == "MDQ_UNRESOLVED_REFERENCE"


def test_a_link_and_an_embed_of_the_same_package():
    out = md({"index.md": "See [[report.mdq#Results]].\n\n![[report.mdq]]\n", "report.mdq": zpkg()})
    assert "Intro." in out and "The numbers." in out
    assert "malformed" not in out


def test_another_entrypoint():
    manifest = MANIFEST.replace("document.md", "main.md")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", manifest)
        z.writestr("main.md", "# Main\n\n## Part two\n")
    out = md({"index.md": "See [[report.mdq#Part two]].\n", "report.mdq": buf.getvalue()})
    assert "[Part two](report.mdq#part-two)" in out


def test_a_text_mdq_is_read_as_text():
    out = md({"index.md": "See [[notes.mdq#Plan]].\n", "notes.mdq": "# Plan\n"})
    assert "[Plan](notes.mdq#plan)" in out


def test_a_broken_package_names_the_package():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "See [[report.mdq]].\n", "report.mdq": zpkg(manifest="nope: 1\n")})
    assert e.value.path == "report.mdq" and "malformed UTF-8" not in str(e.value)


def test_an_encrypted_package_is_denied():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "See [[report.mdq.age]].\n", "report.mdq.age": b"age-encryption.org/v1\n"})
    assert e.value.code == "MDQ_SECURITY_DENIED"
