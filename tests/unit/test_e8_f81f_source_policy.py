"""Epic 8 / E8.1f (F18): `mdq.source_policy` in the public API (for mdq_reader R5). G60.

`mdq.source_policy(entry, fs, *, host_policy=None, library_policy=None) -> SourcePolicy`:

* `requests`: one `SourceRequest(file, network, hosts, security_network)` per metadata file that carries
  `requirements` or `security` (package manifest as `manifest.yaml`, then `.mdq.yaml` files, frontmatter, sidecar),
  with defaults filled in (`optional`, `request`) and host lists normalised (lower case, sorted, no duplicates).
  A host shows these to the user as requests.
* `requested_network` / `requested_hosts`: every request combined most-restrictively, exactly as `test_source`
  combines them (any `none` denies, any `required` requires, host lists intersect).
* `effective`: the policy `test_source` would apply with the same trusted layers. A request never grants:
  with no trusted layers the network is `deny`.

Offline: no transport, no clock; the only I/O is reading the document's files.
"""
import inspect

import pytest

import mdq

pytestmark = pytest.mark.unit

TS = "2026-11-13T12:00:00Z"
URL = "https://example.invalid/stocks/AAPL"
ALLOW = {"network": "allow"}
DECL = ("variables:\n  price:\n    type: number\n    source:\n      kind: http\n      url: " + URL
        + "\n      format: json\n      select: /price\n")
MANIFEST = "format: mdq\nversion: '0.1'\nentrypoint: document.md\nfeatures: [core, package]\n"


def doc(fm=""):
    return "---\n" + DECL + fm + "---\nPrice {{price}}\n"


def test_no_requests_and_no_grants():
    p = mdq.source_policy("d.md", {"d.md": doc()})
    assert isinstance(p, mdq.SourcePolicy)
    assert p.requests == () and p.requested_network == "optional" and p.requested_hosts is None
    assert p.effective["network"] == "deny" and p.effective["network_required"] is False


def test_layers_in_cascade_order_with_defaults():
    fs = {
        ".mdq.yaml": "requirements:\n  hosts: [example.invalid, '*.example.org']\n",
        "sub/.mdq.yaml": "security:\n  network: request\n",
        "sub/d.md": doc("requirements:\n  network: required\n"),
        "sub/d.meta.yaml": "requirements:\n  hosts: [example.invalid]\n",
    }
    p = mdq.source_policy("sub/d.md", fs)
    assert p.requests == (
        mdq.SourceRequest(".mdq.yaml", "optional", ("*.example.org", "example.invalid"), "request"),  # normalised
        mdq.SourceRequest("sub/.mdq.yaml", "optional", None, "request"),
        mdq.SourceRequest("sub/d.md", "required", None, "request"),
        mdq.SourceRequest("sub/d.meta.yaml", "optional", ("example.invalid",), "request"),
    )
    assert p.requested_network == "required" and p.requested_hosts == ("example.invalid",)


@pytest.mark.parametrize("fm,root,network", [
    ("requirements:\n  network: none\n", "requirements:\n  network: required\n", "none"),
    ("security:\n  network: none\n", "", "none"),
    ("", "security:\n  network: none\n", "none"),
    ("requirements:\n  network: required\n", "", "required"),
    ("requirements:\n  network: optional\n", "", "optional"),
])
def test_requested_network_is_most_restrictive(fm, root, network):
    fs = {"d.md": doc(fm)}
    if root:
        fs[".mdq.yaml"] = root
    assert mdq.source_policy("d.md", fs).requested_network == network


def test_disjoint_host_lists_request_no_host():
    fs = {".mdq.yaml": "requirements:\n  hosts: [a.example]\n", "d.md": doc("requirements:\n  hosts: [b.example]\n")}
    assert mdq.source_policy("d.md", fs).requested_hosts == ()


def test_effective_matches_what_test_source_does(fake_transport, assert_mdq_error):
    t = fake_transport({URL: fake_transport.reply(body=b'{"price": 3}')})
    host = {"network": "allow", "hosts": ["example.invalid"], "timeout": 5}
    fs = {"d.md": doc()}
    p = mdq.source_policy("d.md", fs, host_policy=host, library_policy=ALLOW)
    assert p.effective == {"network": "allow", "hosts": ["example.invalid"], "ports": [443], "private_endpoints": [],
                           "max_bytes": 1048576, "timeout": 5, "max_redirects": 0, "max_concurrency": 4,
                           "network_required": False}
    mdq.test_source("d.md", fs, name="price", transport=t, retrieved_at=TS, host_policy=host, library_policy=ALLOW)
    assert t.gets[0]["timeout_ms"] == 5000
    # a document that says none: deny in both
    off = {"d.md": doc("security:\n  network: none\n")}
    assert mdq.source_policy("d.md", off, host_policy=ALLOW, library_policy=ALLOW).effective["network"] == "deny"
    with assert_mdq_error("MDQ_SECURITY_DENIED"):
        mdq.test_source("d.md", off, name="price", transport=t, retrieved_at=TS, host_policy=ALLOW,
                        library_policy=ALLOW)


@pytest.mark.parametrize("host,library", [(None, ALLOW), (ALLOW, None), ({"network": "deny"}, ALLOW)])
def test_a_request_never_grants(host, library):
    fs = {"d.md": doc("requirements:\n  network: required\n  hosts: [example.invalid]\n")}
    p = mdq.source_policy("d.md", fs, host_policy=host, library_policy=library)
    assert p.effective["network"] == "deny" and p.effective["network_required"] is True


def test_trusted_hosts_intersect_with_requested_hosts():
    fs = {"d.md": doc("requirements:\n  hosts: ['*.example.org', example.invalid]\n")}
    p = mdq.source_policy("d.md", fs, host_policy={"network": "allow", "hosts": ["example.invalid"]},
                          library_policy=ALLOW)
    assert p.effective["hosts"] == ["example.invalid"] and p.requested_hosts == ("*.example.org", "example.invalid")


def test_package_manifest_is_a_request_layer():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", MANIFEST + "requirements:\n  network: required\n  hosts: [example.invalid]\n")
        z.writestr("document.md", doc())
    p = mdq.source_policy(mdq.PackageFS(buf.getvalue()))
    assert p.requests == (mdq.SourceRequest("manifest.yaml", "required", ("example.invalid",), "request"),)


def test_errors(assert_mdq_error):
    with assert_mdq_error("MDQ_SOURCE_INVALID", path="d.md"):
        mdq.source_policy("d.md", {"d.md": doc("security:\n  network: maybe\n")})
    with assert_mdq_error("MDQ_SOURCE_INVALID", path=".mdq.yaml"):
        mdq.source_policy("d.md", {"d.md": doc(), ".mdq.yaml": "requirements:\n  ports: [80]\n"})
    with assert_mdq_error("MDQ_SOURCE_INVALID"):
        mdq.source_policy("d.md", {"d.md": doc()}, host_policy={"network": "sometimes"})
    with assert_mdq_error("MDQ_MISSING_IMPORT"):
        mdq.source_policy("nope.md", {"d.md": doc()})
    with pytest.raises(TypeError):
        mdq.source_policy("d.md", {"d.md": doc()}, host_policy="allow")


def test_offline_no_transport_parameter():
    assert "transport" not in inspect.signature(mdq.source_policy).parameters
    assert {"source_policy", "SourcePolicy", "SourceRequest"} <= set(mdq.__all__)
