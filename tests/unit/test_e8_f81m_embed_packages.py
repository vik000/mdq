"""Epic 8 / E8.1m: embedding a package (for mdq_reader R30.8, Victor's decision 2026-12-21).

`![[report.mdq]]` where `report.mdq` is a package (a ZIP archive) embeds the package's page: its entrypoint
member's body, like any embedded file (front matter dropped, `#Heading` and `#^id` fragments work). The embed
reads `report.mdq/<entrypoint>` from inside the archive:

* links and images in it are rebased from the package's folder (`pic.png` -> `report.mdq/pic.png`);
* its own embeds read the package's other members (`report.mdq/part.md`), never the folder around it;
* `report.mdq/<member>` can also be embedded directly;
* the package is read once; a broken package is MDQ_* at the embed naming the package; an `.mdq.age` package
  is MDQ_SECURITY_DENIED (it needs the host's key: open it on its own);
* a `.mdq` file that is plain text is embedded as text, as before.
"""
import io
import zipfile

import pytest

import mdq

pytestmark = pytest.mark.unit

MANIFEST = "format: mdq\nversion: '0.1'\nentrypoint: document.md\nfeatures: [core, package]\n"


def zpkg(files=(("document.md", "# Report\n\nInside the package.\n"),), manifest=MANIFEST):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.yaml", manifest)
        for name, data in files:
            z.writestr(name, data)
    return buf.getvalue()


class Recording:
    def __init__(self, files):
        self.files, self.reads = dict(files), []

    def read(self, path):
        self.reads.append(path)
        return self.files.get(path)


def md(fs, entry="index.md"):
    return mdq.compile(entry, fs).markdown


def test_a_package_embeds_its_page():
    fs = Recording({"index.md": "# Index\n\n![[report.mdq]]\n", "report.mdq": zpkg()})
    out = md(fs)
    assert "# Report" in out and "Inside the package." in out
    assert fs.reads.count("report.mdq") == 1 and "report.mdq/document.md" not in fs.reads  # read from the archive


def test_front_matter_dropped_and_fragments():
    page = "---\ntitle: R\n---\n# Report\n\nIntro.\n\n## Costs\n\nTen. ^ten\n\n## Later\n\nNo.\n"
    fs = {"index.md": "![[report.mdq#Costs]]\n\n![[report.mdq#^ten]]\n", "report.mdq": zpkg((("document.md", page),))}
    out = md(fs)
    assert "title: R" not in out and "## Costs" in out and "Later" not in out and out.count("Ten.") == 2


def test_links_and_images_are_rebased_into_the_package():
    page = "# Report\n\n![chart](pic.png) and [notes](notes.md)\n"
    fs = {"docs/index.md": "![[../report.mdq]]\n", "report.mdq": zpkg((("document.md", page),))}
    out = md(fs, "docs/index.md")
    assert "](../report.mdq/pic.png)" in out and "](../report.mdq/notes.md)" in out


def test_its_own_embeds_read_its_members():
    files = (("document.md", "# Report\n\n![[part.md]]\n"), ("part.md", "From the part.\n"))
    fs = Recording({"index.md": "![[report.mdq]]\n", "report.mdq": zpkg(files),
                    "part.md": "WRONG: the folder's file\n"})
    out = md(fs)
    assert "From the part." in out and "WRONG" not in out and "part.md" not in fs.reads


def test_a_member_can_be_embedded_directly():
    files = (("document.md", "# Report\n"), ("part.md", "Just the part.\n"))
    fs = {"index.md": "![[report.mdq/part.md]]\n", "report.mdq": zpkg(files)}
    assert "Just the part." in md(fs)
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "![[report.mdq/nope.md]]\n", "report.mdq": zpkg(files)})
    assert e.value.code == "MDQ_MISSING_IMPORT"


def test_a_broken_package_names_the_package():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "# I\n\n![[report.mdq]]\n", "report.mdq": zpkg(manifest="format: mdq\n")})
    assert e.value.path == "report.mdq" and "embedded package" in str(e.value)


def test_an_encrypted_package_is_refused():
    with pytest.raises(mdq.MdqError) as e:
        md({"index.md": "# I\n\n![[secret.mdq.age]]\n", "secret.mdq.age": b"age-encryption.org/v1\n"})
    assert e.value.code == "MDQ_SECURITY_DENIED" and "encrypted package" in str(e.value)
    assert (e.value.path, e.value.line) == ("index.md", 3)


def test_a_text_mdq_is_still_text():
    assert "Plain text mdq." in md({"index.md": "![[part.mdq]]\n", "part.mdq": "Plain text mdq.\n"})


def test_inside_a_package_a_nested_package_works_too():
    inner = zpkg((("document.md", "Inner page.\n"),))
    outer = zpkg((("document.md", "# Outer\n\n![[inner.mdq]]\n"), ("inner.mdq", inner)))
    pkg = mdq.PackageFS(outer)
    assert "Inner page." in mdq.compile(pkg).markdown
