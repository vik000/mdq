"""Public API: `compile`, `evaluate`, file systems and result types (E8.1a, G50).

Thin layer over the Rust pipeline (`mdq._internal.compile_document`): argument checks, file-system
adapters and conversion of the result dicts into frozen dataclasses. The sources are never modified:
everything is read through the file system and the result is new text and data.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import PurePath
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple, Union

from mdq import _internal as _internal_module
from mdq._native import MdqError

# The unstable test hooks are deliberately untyped; the public API below is fully typed.
_i: Any = _internal_module

JsonDict = Dict[str, Any]


class Readable(Protocol):
    """Anything with `read(path)`: the bytes or text of a root-relative path, or None if it does not exist."""

    def read(self, path: str) -> Optional[Union[str, bytes]]: ...

__all__ = ["MemoryFS", "DirectoryFS", "PackageFS", "Readable", "FileSystem", "Entry", "Transport", "JsonDict", "CalcValue", "CalcBlock", "DeclaredValue", "SourceDeclaration",
           "Observation", "Unit", "UnitCatalogue", "Result", "Evaluation", "compile", "evaluate", "validate_sources",
           "test_source", "unit_catalogue", "encrypt", "decrypt", "recipient_of", "Block", "outline", "BibEntry", "bibliography",
           "MetadataKey", "read_metadata", "set_metadata", "remove_metadata", "rename_metadata", "VariableUse",
           "variable_uses"]


class MemoryFS:
    """Files held in memory: `{root-relative path: str | bytes}`. Paths use `/` and are case-sensitive."""

    def __init__(self, files: Mapping[str, Union[str, bytes]]) -> None:
        if not isinstance(files, Mapping):
            raise TypeError("MemoryFS takes a mapping of path -> str | bytes")
        for k, v in files.items():
            if not isinstance(k, str) or not isinstance(v, (str, bytes)):
                raise TypeError("MemoryFS takes a mapping of path -> str | bytes")
        self._files = dict(files)

    def read(self, path: str) -> Optional[Union[str, bytes]]:
        return self._files.get(path)


class DirectoryFS:
    """Files under a directory on disk, confined to it (E4.1 rules: `..`, absolute paths and symlinks
    leading outside are MDQ_SECURITY_DENIED). Only reads; never writes."""

    def __init__(self, root: Union[str, "os.PathLike[str]"]) -> None:
        path = os.fspath(root)
        if not isinstance(path, str):
            raise TypeError("DirectoryFS root must be a str or path")
        if not os.path.isdir(path):
            raise ValueError("DirectoryFS root must be an existing directory")
        self._root: str = path

    def read(self, path: str) -> Optional[bytes]:
        try:
            real = _i.path_confine(self._root, path)
        except MdqError as e:
            if e.code == "MDQ_MISSING_IMPORT":
                return None
            raise
        with open(real, "rb") as f:
            data: bytes = f.read()
        return data


class PackageFS:
    """The files of a `.mdq` package, or of a whole-package encrypted `.mdq.age` (decrypted with the
    host's `identities` / `passphrase`). Opening checks everything (hostile zip, manifest, entrypoint) and
    never fetches. Read-only; `mdq.compile(pkg)` compiles the entrypoint."""

    def __init__(self, data: bytes, *, identities: Optional[Sequence[str]] = None, passphrase: Optional[str] = None,
                 limits: Optional[Mapping[str, int]] = None, max_work_factor: int = 20) -> None:
        if not isinstance(data, bytes):
            raise TypeError("PackageFS takes the package as bytes")
        self.encrypted: bool = bool(_i.age_is(data))
        ids = list(identities) if identities is not None else None
        p: JsonDict
        if self.encrypted:
            p = _i.package_open_age(data, ids, passphrase, limits, max_work_factor)
        else:
            p = _i.package_open(data, limits)
        self.manifest: JsonDict = {k: p[k] for k in ("format", "version", "entrypoint", "features")}
        self.entrypoint: str = p["entrypoint_member"]
        self.metadata: JsonDict = p["metadata"]
        self.requests: JsonDict = p["requests"]
        self.files: Tuple[str, ...] = tuple(p["files"])
        self.directories: Tuple[str, ...] = tuple(p["directories"])
        # Member names are unique in NFC (E7.1); look paths up the same way.
        self._by_id: Dict[str, bytes] = {_i.path_identity(n): d for n, d in p["files"].items()}

    def read(self, path: str) -> Optional[bytes]:
        return self._by_id.get(_i.path_identity(path))

    def _info(self) -> JsonDict:
        return {"metadata": self.metadata, "requests": self.requests, "encrypted": self.encrypted}


@dataclass(frozen=True)
class Observation:
    """A host-supplied exchange-rate observation, as applied by a `to <currency>` conversion (F15 provenance).
    `from_currency`/`to_currency` because `from` is a Python keyword."""
    id: Optional[str]
    from_currency: str
    to_currency: str
    rate: Decimal
    observed_at: str  # exactly as supplied
    provider: str
    market: Optional[str]


@dataclass(frozen=True)
class CalcValue:
    name: str
    line: int
    column: int
    type: str  # "decimal" | "quantity" | "money"
    value: Decimal
    unit: Optional[str]
    currency: Optional[str]
    display: str
    # Observations applied by `to <currency>` on this line (empty when the line converts no currency).
    observations: Tuple[Observation, ...] = ()


@dataclass(frozen=True)
class Unit:
    """One unit of the canonical catalogue (spec/units.tsv). `scale`/`offset` are exact (a decimal or `n/d`)."""
    symbol: str
    name: str
    category: str
    dimension: str
    base_unit: str
    kind: str  # "linear" | "absolute_temperature" | "difference"
    scale: str
    offset: str


@dataclass(frozen=True)
class UnitCatalogue:
    version: str
    units: Tuple[Unit, ...]

    def get(self, symbol: str) -> Optional[Unit]:
        """The unit with this exact (case-sensitive) symbol, or None."""
        for u in self.units:
            if u.symbol == symbol:
                return u
        return None


@dataclass(frozen=True)
class CalcBlock:
    path: str
    line: int  # 1-based line of the opening fence
    source: str  # block content as written (without the fence lines)
    results: Tuple[CalcValue, ...]


@dataclass(frozen=True)
class DeclaredValue:
    """A declared variable (`type`/`source` under `variables:`) with its value: from the snapshot
    (then `retrieved_at` and `source` are set) or from `inputs`."""
    name: str  # dotted name under `variables:`
    type: str  # "number" | "string" | "boolean" | "date"
    value: Any  # Decimal | str | bool | "YYYY-MM-DD"
    unit: Optional[str]
    retrieved_at: Optional[str]
    source: Optional[JsonDict]


@dataclass(frozen=True)
class Condition:
    """One `:::if` or `:::for` container of a compiled file and what compiling did with it (E8.1l), so a host can
    show which parts are hidden without evaluating conditions itself."""
    path: str  # root-relative file the container is in (the entry, or an imported file)
    line: int  # 1-based line of the container's opening fence in that file
    kind: str  # "if" | "for"
    reached: int  # times it was evaluated: 0 inside an excluded branch or a loop over an empty list
    included: int  # "if": times its body was kept; "for": times its body was repeated in all


@dataclass(frozen=True)
class UnresolvedLink:
    """A `[[reference]]` kept as a link although its target is missing (E8.1p, `compile(missing_links="keep")`)."""
    path: str  # root-relative file the reference is written in (the entry, or an embedded page)
    line: int  # 1-based line of the `[[` in that file
    column: int  # 1-based column of the `[[`
    target: str  # the reference as written between `[[` and `]]`, without its `|label`
    file: str  # root-relative path of the file it names (a name map's path when one matched)
    missing: str  # "file" | "heading" | "block"


@dataclass(frozen=True)
class Evaluation:
    metadata: JsonDict
    provenance: Tuple[Tuple[str, str], ...]
    calc: Tuple[CalcBlock, ...]
    values: Tuple[DeclaredValue, ...]
    conditions: Tuple[Condition, ...] = ()  # E8.1l: every if/for container, entry file first


@dataclass(frozen=True)
class Result(Evaluation):
    markdown: str = ""
    unresolved: Tuple[UnresolvedLink, ...] = ()  # E8.1p: references kept although their target is missing


@dataclass(frozen=True)
class SourceDeclaration:
    """A declared variable (E6.1), checked offline."""
    name: str
    type: str
    unit: Optional[str]
    source: Optional[JsonDict]  # None = host-supplied
    url: Optional[str]  # http sources: the URL with its arguments filled in


@dataclass(frozen=True)
class SourceRequest:
    """One metadata file's network request (`requirements`/`security`), defaults filled in. A request never
    grants anything: it is what a host shows the user when asking for permission."""
    file: str  # the metadata file (`manifest.yaml` for a package manifest)
    network: str  # "none" | "optional" | "required"
    hosts: Optional[Tuple[str, ...]]  # None = this file lists no hosts
    security_network: str  # "request" | "none"


@dataclass(frozen=True)
class SourcePolicy:
    """A document's network requests and the policy `test_source` would apply with the same trusted layers (F18)."""
    requests: Tuple[SourceRequest, ...]  # cascade order: manifest, project, directories, frontmatter, sidecar
    requested_network: str  # every request combined most-restrictively: "none" | "optional" | "required"
    requested_hosts: Optional[Tuple[str, ...]]  # intersection of the files' host lists; None = no file lists hosts
    effective: JsonDict  # network ("allow"|"deny"), hosts, ports, private_endpoints, limits, network_required


_LIMITS = ("max_iterations", "max_depth", "max_expansions", "max_bytes")

FileSystem = Union[MemoryFS, DirectoryFS, PackageFS, Mapping[str, Union[str, bytes]], Readable]
Entry = Union[str, PurePath, PackageFS, None]
Transport = Callable[[JsonDict], JsonDict]


def _reader(fs: Any) -> Callable[[str], Any]:
    if isinstance(fs, Mapping):
        fs = MemoryFS(fs)
    read: Any = getattr(fs, "read", None)
    if not callable(read):
        raise TypeError("fs must be a MemoryFS, a DirectoryFS, a dict, or an object with read(path)")
    reader: Callable[[str], Any] = read
    return reader


def _entry(entry: Any) -> str:
    if isinstance(entry, PurePath):
        return entry.as_posix()
    if not isinstance(entry, str):
        raise TypeError("entry must be a str or a path (root-relative)")
    return entry


def _limits(limits: Optional[Mapping[str, int]]) -> Dict[str, int]:
    if limits is None:
        return {}
    if not isinstance(limits, Mapping):
        raise TypeError("limits must be a dict")
    out: Dict[str, int] = {}
    for k, v in limits.items():
        if k not in _LIMITS:
            raise ValueError(f"unknown limit {k!r} (known: {', '.join(_LIMITS)})")
        if isinstance(v, bool) or not isinstance(v, int):
            raise TypeError(f"limit {k} must be an int")
        if v < 1:
            raise ValueError(f"limit {k} must be at least 1")
        out[k] = v
    return out


def _target(entry: Any, fs: Any) -> Tuple[str, Any, Optional[JsonDict]]:
    """(entry, fs, package info): `compile(pkg)` and `compile(None, pkg)` use the package's entrypoint."""
    if fs is None and isinstance(entry, PackageFS):
        entry, fs = None, entry
    if isinstance(fs, PackageFS):
        return (fs.entrypoint if entry is None else _entry(entry)), fs, fs._info()
    if fs is None:
        raise TypeError("fs is required (a MemoryFS, DirectoryFS, PackageFS, dict, or object with read(path))")
    return _entry(entry), fs, None


def _run(entry: Any, fs: Any, inputs: Any, limits: Optional[Mapping[str, int]], data: JsonDict, **kw: Any) -> JsonDict:
    if inputs is not None and not isinstance(inputs, Mapping):
        raise TypeError("inputs must be a dict")
    path, target, package = _target(entry, fs)
    r: JsonDict = _i.compile_document(path, _reader(target), dict(inputs) if inputs is not None else None,
                                      **kw, **_limits(limits), **data, package=package)
    return r


def _data(snapshot: Any, observations: Any, valuation: Any, market: Any, pins: Any) -> JsonDict:
    return {"snapshot": snapshot, "observations": observations, "valuation": valuation, "market": market, "pins": pins}


def _values(raw: List[JsonDict]) -> Tuple[DeclaredValue, ...]:
    return tuple(DeclaredValue(**v) for v in raw)


def _conditions(raw: List[JsonDict]) -> Tuple[Condition, ...]:
    return tuple(Condition(**c) for c in raw)


def _observation(o: JsonDict) -> Observation:
    return Observation(o["id"], o["from"], o["to"], o["rate"], o["observed_at"], o["provider"], o["market"])


def _calc_value(v: JsonDict) -> CalcValue:
    obs = tuple(_observation(o) for o in v.pop("observations"))
    return CalcValue(**v, observations=obs)


def _blocks(raw: List[JsonDict]) -> Tuple[CalcBlock, ...]:
    return tuple(CalcBlock(b["path"], b["line"], b["source"], tuple(_calc_value(dict(v)) for v in b["results"]))
                 for b in raw)


def _link_options(names: Any, missing_links: Any) -> JsonDict:
    """E8.1p: the name map and the missing-links choice, checked."""
    if missing_links not in ("error", "keep"):
        raise ValueError("missing_links must be 'error' or 'keep'")
    if names is not None:
        if not isinstance(names, Mapping) or not all(isinstance(k, str) and isinstance(v, str) for k, v in names.items()):
            raise TypeError("names must map str to str")
        names = dict(names)
    return {"names": names, "keep_missing_links": missing_links == "keep"}


def unit_catalogue() -> UnitCatalogue:
    """The canonical unit catalogue this build evaluates with, and its version (also in `version_info()`).
    Hosts show units with it; the library never reads it from disk at run time."""
    from mdq._native import version_info
    units = tuple(Unit(u["symbol"], u["name"], u["category"], u["dimension"], u["base_unit"], u["kind"], u["scale"],
                       u["offset"]) for u in _i.unit_table())
    return UnitCatalogue(version_info()["unit_catalogue"], units)


def compile(entry: Entry, fs: Optional[FileSystem] = None, *, inputs: Optional[Mapping[str, Any]] = None, profile: str = "commonmark",
            calc_blocks: str = "remove", limits: Optional[Mapping[str, int]] = None, allow_plaintext: bool = False,
            snapshot: Optional[Sequence[JsonDict]] = None, observations: Optional[Sequence[Mapping[str, str]]] = None,
            valuation: Optional[str] = None, market: Optional[str] = None,
            pins: Optional[Mapping[str, Mapping[str, str]]] = None, names: Optional[Mapping[str, str]] = None,
            missing_links: str = "error") -> Result:
    """Compile the document `entry` (root-relative) read from `fs` into portable Markdown.

    `inputs` are host values visible as `variables.<name>` (the top metadata layer; numbers as int or
    Decimal, never float); they also fill declared host-supplied variables. `snapshot` holds recorded
    values for declared source variables (never fetched here). `observations`/`valuation`/`market`/`pins`
    are FX data for currency conversions in calc. `calc_blocks="remove"` leaves ```calc blocks out of the
    output, `"keep"` keeps their source; their results are always in `Result.calc`. `Result.conditions` lists
    every `:::if`/`:::for` container with what was done with it (kept, left out, repeated n times).
    `compile(pkg)` compiles a PackageFS's entrypoint; an encrypted package needs `allow_plaintext=True`.

    E8.1p, both off by default (spec 3): `names` is the host's name map for name-only references and embeds
    (`[[setup]]`, `![[setup#Intro]]`): the name as written (no `/`) to a root-relative path, used only when the
    relative path does not exist; mdq never searches for files. `missing_links="keep"` keeps a `[[reference]]` to
    a missing file, heading or block as a link to the file it names and lists it in `Result.unresolved`, instead
    of raising MissingImportError / UnresolvedReferenceError. Embeds of missing files still fail.
    """
    if calc_blocks not in ("remove", "keep"):
        raise ValueError("calc_blocks must be 'remove' or 'keep'")
    if not isinstance(allow_plaintext, bool):
        raise TypeError("allow_plaintext must be a bool")
    r = _run(entry, fs, inputs, limits, _data(snapshot, observations, valuation, market, pins),
             profile=profile, keep_calc=calc_blocks == "keep", markdown=True, allow_plaintext=allow_plaintext,
             **_link_options(names, missing_links))
    return Result(metadata=r["metadata"], provenance=tuple(map(tuple, r["provenance"])), calc=_blocks(r["calc"]),
                  values=_values(r["values"]), conditions=_conditions(r["conditions"]), markdown=r["markdown"],
                  unresolved=tuple(UnresolvedLink(**u) for u in r["unresolved"]))


def evaluate(entry: Entry, fs: Optional[FileSystem] = None, *, inputs: Optional[Mapping[str, Any]] = None,
             limits: Optional[Mapping[str, int]] = None, snapshot: Optional[Sequence[JsonDict]] = None,
             observations: Optional[Sequence[Mapping[str, str]]] = None, valuation: Optional[str] = None,
             market: Optional[str] = None, pins: Optional[Mapping[str, Mapping[str, str]]] = None,
             names: Optional[Mapping[str, str]] = None, missing_links: str = "error") -> Evaluation:
    """Like `compile`, but returns only the data (metadata, calc results, declared values, conditions); no Markdown.
    `names` and `missing_links` as in `compile` (E8.1p), so a host gets the same answer from both."""
    r = _run(entry, fs, inputs, limits, _data(snapshot, observations, valuation, market, pins), markdown=False,
             **_link_options(names, missing_links))
    return Evaluation(r["metadata"], tuple(map(tuple, r["provenance"])), _blocks(r["calc"]), _values(r["values"]),
                      _conditions(r["conditions"]))


def validate_sources(entry: Entry, fs: Optional[FileSystem] = None) -> Tuple[SourceDeclaration, ...]:
    """Every declared variable of the document's effective metadata (manifest and all metadata files),
    checked offline: schema, URL form, type and selection syntax. No I/O beyond reading the files."""
    path, target, package = _target(entry, fs)
    return tuple(SourceDeclaration(**d) for d in _i.validate_document_sources(path, _reader(target), package))


def source_policy(entry: Entry, fs: Optional[FileSystem] = None, *, host_policy: Optional[JsonDict] = None,
                  library_policy: Optional[JsonDict] = None) -> SourcePolicy:
    """The document's network requests (manifest and every metadata file) and the effective policy that
    `test_source` would apply with these trusted layers. Offline: no transport, no clock. With no trusted
    layers the effective network is "deny": a request never grants (sources-and-permissions.md section 4)."""
    path, target, package = _target(entry, fs)
    r = _i.document_source_policy(path, _reader(target), host_policy, library_policy, package)

    def hosts(h: Optional[List[str]]) -> Optional[Tuple[str, ...]]:
        return None if h is None else tuple(h)
    reqs = tuple(SourceRequest(q["file"], q["network"], hosts(q["hosts"]), q["security_network"]) for q in r["requests"])
    return SourcePolicy(reqs, r["requested_network"], hosts(r["requested_hosts"]), r["effective"])


def test_source(entry: Entry, fs: Optional[FileSystem] = None, *, name: str, transport: Transport, retrieved_at: str,
                host_policy: Optional[JsonDict] = None, library_policy: Optional[JsonDict] = None,
                allow_network: bool = True, headers: Optional[Mapping[str, str]] = None) -> JsonDict:
    """One authorised retrieval of the declared variable `name` through the host's `transport` (E6.5).

    The network is allowed only if BOTH `host_policy` and `library_policy` say so; the document's requests
    (manifest, metadata files) can only narrow that. Returns a snapshot entry for `compile(snapshot=[...])`.
    `retrieved_at` is supplied by the host (`YYYY-MM-DDTHH:MM:SSZ`); the library never reads the clock.
    """
    if not isinstance(name, str):
        raise TypeError("name must be a str")
    path, target, package = _target(entry, fs)
    r: JsonDict = _i.test_document_source(path, _reader(target), name, host_policy, library_policy, transport,
                                          retrieved_at, allow_network, headers, package)
    return r


setattr(test_source, "__test__", False)  # not a pytest test, despite the name


# ---- E8.1g age encryption in the public API (for mdq_reader R14) ----


def _age_arg(value: Any, name: str) -> Optional[List[str]]:
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not all(isinstance(v, str) for v in value):
        raise TypeError(f"{name} must be a sequence of str")
    return list(value)


def encrypt(data: bytes, *, passphrase: Optional[str] = None, recipients: Optional[Sequence[str]] = None,
            work_factor: int = 18) -> bytes:
    """`data` encrypted as an age v1 file, to a `passphrase` (scrypt, log2 N = `work_factor`) or to X25519
    `recipients` (`age1...`), exactly one of the two. The result opens with `decrypt`, with `PackageFS` (a whole
    package) and with any age tool. The random bytes come from the operating system (`os.urandom`): the core
    never reads them itself. ValueError for a bad argument (a malformed recipient, both or neither key)."""
    if not isinstance(data, bytes):
        raise TypeError("encrypt takes bytes")
    pks = _age_arg(recipients, "recipients")
    if passphrase is not None and not isinstance(passphrase, str):
        raise TypeError("passphrase must be a str")
    if (passphrase is None) == (not pks):
        raise ValueError("give either recipients or a passphrase (not both, not neither)")
    if passphrase == "":
        raise ValueError("the passphrase is empty")
    random = os.urandom(_i.age_random_len(len(pks or ()), passphrase is not None))
    return bytes(_i.age_encrypt(data, random, pks, passphrase, work_factor))


def decrypt(data: bytes, *, identities: Optional[Sequence[str]] = None, passphrase: Optional[str] = None,
            max_work_factor: int = 20) -> bytes:
    """The plaintext of age v1 file `data`, opened with `identities` (`AGE-SECRET-KEY-1...`) or a `passphrase`.
    A wrong key, a damaged file or a work factor above `max_work_factor` raises `MdqError` (as `PackageFS` does
    for an encrypted package)."""
    if not isinstance(data, bytes):
        raise TypeError("decrypt takes bytes")
    if passphrase is not None and not isinstance(passphrase, str):
        raise TypeError("passphrase must be a str")
    return bytes(_i.age_decrypt(data, _age_arg(identities, "identities"), passphrase, max_work_factor))


def recipient_of(identity: str) -> str:
    """The public `age1...` recipient of an `AGE-SECRET-KEY-1...` identity (to encrypt again for its owner)."""
    if not isinstance(identity, str):
        raise TypeError("identity must be a str")
    return str(_i.age_recipient(identity.strip()))


@dataclass(frozen=True)
class Block:
    """One block of a source file's outline (E8.1h). Lines are 1-based and inclusive; offsets are 0-based code point
    indices into the text, `end` exclusive and before the last line's line ending. Replacing `text[start:end]` changes
    this block and nothing else."""
    kind: str  # "front_matter" | "container" | "paragraph" | "heading" | "code_fence" | "code_indented" | "html" | "hr"
    start_line: int
    end_line: int
    start: int
    end: int
    # paragraphs and headings: (start, end) of the inline text on each line, without `> `, list markers or `#`
    segments: Tuple[Tuple[int, int], ...]
    name: Optional[str]  # containers: the name after the colons
    attrs: Tuple[Tuple[str, str], ...]  # containers: the attributes, in order
    parent: Optional[int]  # index in the outline of the innermost container holding this block


def outline(text: str) -> Tuple[Block, ...]:
    """The blocks of one source file, in order (a container before the blocks it holds): its front matter, its
    `:::` containers and its leaf blocks. Nothing is evaluated (no imports, variables or calc). A container syntax
    error raises `MdqError` with its line."""
    if not isinstance(text, str):
        raise TypeError("outline takes the text as a str")
    return tuple(
        Block(kind=b["kind"], start_line=b["first_line"] + 1, end_line=b["end_line"], start=b["start"], end=b["end"],
              segments=tuple((a, e) for a, e in b["segments"]), name=b["name"],
              attrs=tuple((k, v) for k, v in b["attrs"]), parent=b["parent"])
        for b in _i.outline(text))


@dataclass(frozen=True)
class BibEntry:
    """One entry of a document's bibliography (E8.1i), as `[@key]` cites it. `authors` are (family, given) pairs;
    `label` is the name a citation shows before the year, e.g. `Smith` or `Smith and Jones` (`et al.` included)."""
    key: str
    type: str
    authors: Tuple[Tuple[str, str], ...]
    et_al: bool
    year: Optional[str]
    title: Optional[str]
    container: Optional[str]
    label: str


def bibliography(entry: Entry, fs: Optional[FileSystem] = None) -> Tuple[BibEntry, ...]:
    """The entries of every bibliography the document declares (`bibliography:` in its frontmatter, sidecar,
    directory or project metadata, or a package manifest), in file order then entry order. Offline: reads only
    the files. A missing or malformed bibliography, or a key defined twice, raises `MdqError` as compiling would."""
    path, target, package = _target(entry, fs)
    return tuple(
        BibEntry(key=e["key"], type=e["type"], authors=tuple((f, g) for f, g in e["authors"]), et_al=e["et_al"],
                 year=e["year"], title=e["title"], container=e["container"], label=e["label"])
        for e in _i.document_bibliography(path, _reader(target), package))


# ---- E8.1j front-matter editor (for mdq_reader R18) ----

MetadataKey = Union[str, Sequence[str]]


def _meta_args(text: Any, key: Any, kind: Any) -> List[str]:
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if kind not in ("markdown", "yaml"):
        raise ValueError('kind must be "markdown" or "yaml"')
    path = [key] if isinstance(key, str) else list(key)
    if not path or not all(isinstance(k, str) for k in path):
        raise TypeError("key must be a str or a non-empty sequence of str")
    return path


def read_metadata(text: str, *, kind: str = "markdown") -> JsonDict:
    """The metadata written in this one text, as the strict YAML loader reads it: a Markdown document's front matter
    (`kind="markdown"`, `{}` when it has none) or a whole metadata file (`kind="yaml"`). Numbers are `Decimal`.
    Nothing else is read (no sidecars, no cascade: `evaluate` gives the effective metadata). Invalid YAML raises
    `MetadataError` with its line."""
    _meta_args(text, "k", kind)
    r: JsonDict = _i.metadata_read(text, kind)
    return r


def set_metadata(text: str, key: MetadataKey, value: Any, *, kind: str = "markdown") -> str:
    """`text` with one metadata key set; every other byte unchanged (comments, order, quoting, line ends).

    `key` is a top-level key (`"title"`) or a path of mapping keys (`("variables", "price", "source", "url")`); missing
    parent mappings are created, and a document with no front matter gets one. `value` may be None, bool, int,
    `Decimal`, str, or lists and dicts of those (float is refused: write a `Decimal`). An existing value is replaced in
    place; a new key goes after the last key of its mapping. An edit that cannot be made safely (inside a flow mapping
    such as `{a: 1}`, or a result that would not read back as exactly this change) raises `MetadataError` and
    nothing is changed."""
    path = _meta_args(text, key, kind)
    r: str = _i.metadata_edit(text, path, "set", value=value, kind=kind)
    return r


def remove_metadata(text: str, key: MetadataKey, *, kind: str = "markdown") -> str:
    """`text` without one metadata key and its value; every other byte unchanged. A nested mapping left empty becomes
    `key: {}`; a front matter left with nothing in it is removed with its `---` lines. A key that does not exist raises
    `MetadataError`."""
    path = _meta_args(text, key, kind)
    r: str = _i.metadata_edit(text, path, "remove", kind=kind)
    return r


def rename_metadata(text: str, key: MetadataKey, new_name: str, *, kind: str = "markdown") -> str:
    """`text` with one metadata key renamed in place (its value, position and comment kept). Raises `MetadataError` if
    the key does not exist or `new_name` is already a key of the same mapping."""
    path = _meta_args(text, key, kind)
    if not isinstance(new_name, str):
        raise TypeError("new_name must be a str")
    r: str = _i.metadata_edit(text, path, "rename", new_name=new_name, kind=kind)
    return r


@dataclass(frozen=True)
class VariableUse:
    """One place a source file names a variable (E8.1k). `start`/`end` are 0-based code point indices into the text
    (`end` exclusive) covering the name as written; `line`/`column` (1-based, column in code points) locate `start`.
    `kind`: "text" (`{{name}}` in Markdown text), "attribute" (`{{name}}` in a container attribute value),
    "condition" (`:::if {var="name"}`, `:::for {each="name"}`), "calc" (a bare name in a calc expression that
    refers to a metadata variable), "calc_result" (the name a calc line assigns, as `calc.<name>`) or "calc_local" (a
    bare name in a calc expression that refers to an earlier line of its block, as `calc.<name>`)."""
    kind: str
    name: str
    start: int
    end: int
    line: int
    column: int


def variable_uses(text: str) -> Tuple[VariableUse, ...]:
    """Every use of a variable in one source file, in source order (E8.1k). Nothing is evaluated: no imports, metadata
    or calc results. A `:::for` loop variable is not a document variable and is left out. A malformed `{{`, container
    or calc block raises `MdqError` with its line, so a list is never partial."""
    if not isinstance(text, str):
        raise TypeError("variable_uses takes the text as a str")
    return tuple(VariableUse(kind=u["kind"], name=u["name"], start=u["start"], end=u["end"], line=u["line"],
                             column=u["column"]) for u in _i.variable_uses(text))
