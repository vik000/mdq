"""Epic 8 / E8.1g (F21): age encryption in the public API (for mdq_reader R14). G61.

The core has encrypted since E7.3, but only `mdq._internal` exposed it, with caller-supplied random bytes. A host
(mdq_reader) must use the public API only, so:

* `mdq.encrypt(data, *, passphrase=None, recipients=None, work_factor=18) -> bytes`: exactly one of passphrase or
  recipients; the randomness comes from `os.urandom` in the Python layer (the core still never reads it).
* `mdq.decrypt(data, *, identities=None, passphrase=None, max_work_factor=20) -> bytes`: MdqError on a wrong key
  or damaged file, like `PackageFS`.
* `mdq.recipient_of(identity) -> str`: the `age1...` recipient of an identity, to encrypt again for its owner.
"""
import io
import zipfile

import pyrage
import pytest

import mdq

pytestmark = pytest.mark.unit

ID = pyrage.x25519.Identity.generate()
SK, PK = str(ID), str(ID.to_public())
WF = 2  # a tiny scrypt cost keeps the tests fast


def test_public_names():
    for name in ("encrypt", "decrypt", "recipient_of"):
        assert name in mdq.__all__ and callable(getattr(mdq, name))


@pytest.mark.parametrize("data", [b"", b"hello", bytes(range(256)) * 300])
def test_passphrase_round_trip(data):
    ct = mdq.encrypt(data, passphrase="harbour cafe", work_factor=WF)
    assert ct.startswith(b"age-encryption.org/v1\n")
    assert mdq.decrypt(ct, passphrase="harbour cafe") == data
    assert pyrage.passphrase.decrypt(ct, "harbour cafe") == data  # any age tool opens it


def test_recipient_round_trip_and_interop():
    ct = mdq.encrypt(b"secret", recipients=[PK])
    assert mdq.decrypt(ct, identities=[SK]) == b"secret"
    assert pyrage.decrypt(ct, [ID]) == b"secret"
    other = pyrage.x25519.Identity.generate()
    two = mdq.encrypt(b"x", recipients=[PK, str(other.to_public())])
    assert mdq.decrypt(two, identities=[str(other)]) == b"x"


def test_fresh_randomness_every_time():
    assert mdq.encrypt(b"same", recipients=[PK]) != mdq.encrypt(b"same", recipients=[PK])


def test_recipient_of():
    assert mdq.recipient_of(SK) == PK
    assert mdq.recipient_of(f"  {SK}\n") == PK
    with pytest.raises(ValueError):
        mdq.recipient_of("AGE-SECRET-KEY-1NOPE")
    with pytest.raises(TypeError):
        mdq.recipient_of(b"bytes")  # type: ignore[arg-type]


def test_wrong_key_is_mdq_error():
    ct = mdq.encrypt(b"secret", passphrase="right", work_factor=WF)
    with pytest.raises(mdq.MdqError):
        mdq.decrypt(ct, passphrase="wrong")
    with pytest.raises(mdq.MdqError):
        mdq.decrypt(mdq.encrypt(b"s", recipients=[PK]), identities=[str(pyrage.x25519.Identity.generate())])
    with pytest.raises(mdq.MdqError):
        mdq.decrypt(ct[:-5] + b"xxxxx", passphrase="right")  # damaged
    with pytest.raises(mdq.MdqError):
        mdq.decrypt(b"not age at all", passphrase="right")


def test_work_factor_cap_on_decrypt():
    ct = mdq.encrypt(b"s", passphrase="p", work_factor=10)
    with pytest.raises(mdq.MdqError):
        mdq.decrypt(ct, passphrase="p", max_work_factor=9)
    assert mdq.decrypt(ct, passphrase="p", max_work_factor=10) == b"s"


@pytest.mark.parametrize("kwargs, err", [
    ({}, ValueError),
    ({"passphrase": "p", "recipients": [PK]}, ValueError),
    ({"passphrase": ""}, ValueError),
    ({"recipients": []}, ValueError),
    ({"recipients": ["age1nope"]}, ValueError),
    ({"recipients": PK}, TypeError),  # a bare str is not a list of recipients
    ({"passphrase": b"p"}, TypeError),
    ({"passphrase": "p", "work_factor": 0}, ValueError),
    ({"passphrase": "p", "work_factor": 99}, ValueError),
    ({"passphrase": "p", "work_factor": True}, TypeError),
])
def test_bad_arguments(kwargs, err):
    with pytest.raises(err):
        mdq.encrypt(b"x", **kwargs)


def test_data_must_be_bytes():
    with pytest.raises(TypeError):
        mdq.encrypt("text", passphrase="p")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        mdq.decrypt("text", passphrase="p")  # type: ignore[arg-type]


def test_encrypted_package_opens_with_packagefs():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.yaml", "format: mdq\nversion: '0.1'\nentrypoint: document.md\nfeatures: [core, package]\n")
        z.writestr("document.md", "# Hello\n")
    pkg = mdq.encrypt(buf.getvalue(), passphrase="lighthouse keeper", work_factor=WF)
    fs = mdq.PackageFS(pkg, passphrase="lighthouse keeper")
    assert fs.encrypted and fs.read("document.md") == b"# Hello\n"
    fs = mdq.PackageFS(mdq.encrypt(buf.getvalue(), recipients=[mdq.recipient_of(SK)]), identities=[SK])
    assert fs.read("document.md") == b"# Hello\n"
