# MDQ Library — Roadmap

Updated with every commit. Estimates are in sessions (one session = one feature cycle: Rust, tests, docs,
commit message; about 25–40 minutes at the measured pace), rough, about ±50%. Feature definitions and tests: `docs/TEST_PLAN.md` section 4.

**Last update:** E1.8 rounding in calc: `average = sales / orders round 2` rounds to decimal places (half-even, unit kept), spec 8.1, 8.5, 8.7 and 8.9 updated (for mdq_reader R46 Templates, Victor's decision 2026-12-23; 6047 passed). Before that: E8.1p name-only references and kept missing links: `compile(names=...)` is the host's name map for `[[setup]]` / `![[setup]]` (used only when the relative path does not exist; mdq never searches), and `compile(missing_links="keep")` keeps a `[[link]]` to a missing file, heading or block as a link and reports it in `Result.unresolved` instead of failing the page; both off by default, spec 3 updated (also on `evaluate`; for mdq_reader R33 Backlinks, Victor's decision 2026-12-21; 5989 passed). Before that: E8.1o an embedded page brings its own variables: plain `variables:` values in its frontmatter fill in names the document does not define, the document's values win (for mdq_reader R30.9, Victor's decision 2026-12-21; 5957 passed). Before that: E8.1n referencing a package: `[[name.mdq#Heading]]` looks the heading up in the package's page, not in the archive's bytes (for mdq_reader R30.8, Victor's decision 2026-12-21; 5947 passed). Before that: E8.1m embedding a package: `![[name.mdq]]` embeds the package's page, read from inside the archive (links, images and its own embeds resolve to its members; for mdq_reader R30.8, Victor's decision 2026-12-21). Before that: E8.1l `Result.conditions` / `Evaluation.conditions`: every `:::if`/`:::for` container with how often it was evaluated and kept or repeated, counted by the evaluator (for mdq_reader R26, Conditions and loops; 5929 passed). Before that: E8.1k public `mdq.variable_uses()`: every place one source file names a variable (text, attributes, :::if/:::for, calc names and results) with code point offsets, nothing evaluated (for mdq_reader R19, Rename a variable; 5919 passed). Before that: E8.1j public front-matter editor: `mdq.read_metadata()`, `mdq.set_metadata()`, `mdq.remove_metadata()`, `mdq.rename_metadata()`; one key changes, every other byte stays (for mdq_reader R18, Properties and sources). Before that: E8.1i public `mdq.bibliography()`: a document's bibliography entries (key, authors, year, title, label), offline (for mdq_reader R17, the citation picker; 5839 passed). Before that: E8.1h public `mdq.outline()`: a source file's blocks with lines and offsets, nothing evaluated (for mdq_reader R15, the block editor; 5828 passed). Before that: E8.1g public `mdq.encrypt()` / `mdq.decrypt()` / `mdq.recipient_of()` (for mdq_reader R14; 5814 passed). Before that: E8.1f public `mdq.source_policy()`: a document's network requests and the effective policy, offline (for mdq_reader R5; 5793 passed). Before that: E8.1e calc provenance (`CalcValue.observations`) and public `mdq.unit_catalogue()` (for mdq_reader R4; 5777 passed). Before that: E3.4b variables in container attributes, e.g. `:::details {title="{{x}}"}` (G31a, found by mdq_reader R3; 5752 passed). Before that: E5.5 export profile `rich` (5713 passed). Before that: examples (8 projects, 19 recorded transcripts) and a generated cheatsheet built (5698 passed); CI paused (3.10-3.13 green locally, 3.9 stubtest issue).

## Status

| Epic | Status | Features | Commit | Sessions left |
|---|---|---|---|---|
| 0 Foundations | done | scaffold, versions, diagnostics, panic watchdog | 88d6173 | 0 |
| 1 Calc (F11–F15) | done | E1.1–E1.7 decimal, units, lexer, parser, evaluator, FX, rendering, E1.8 rounding | 88d6173 (E1.1–E1.5), e2f5aa1, 95c7f90 | 0 |
| 2 Metadata and variables | done | E2.1 frontmatter, E2.2 YAML, E2.3 merge/cascade, E2.4 interpolation and escaping | 8962058, 1d797a0, a4cfc4b, 6f26fe2 | 0 |
| 3 Structure and containers | done | E3.1 UTF-8 ✔ (59509ac), E3.2 block parser and directive scan ✔ (2a00403), E3.3 `attrs_parse`/`container_parse` ✔ (ae0f097), E3.4 `container_eval` ✔ (d06c11c), E3.4b attribute interpolation ✔ | | 0 |
| Build | done | Rust of E1.6–E3.2 compiles; all tests pass | | 0 |
| 4 Composition and references (F04–F07) | done | E4.1 paths and confinement ✔, E4.2 heading text/slugs/dedupe ✔, E4.3 block IDs and `resolve_ref` ✔, E4.4 import expansion ✔, E4.5 link rebasing ✔ | | 0 |
| 5 Rich features and export (F10, F23) | done | E5.1 highlight/callout/details/columns ✔, E5.2a math/footnotes ✔ (fixes: fixed point 1f8c87b, backticks 3544e4b), E5.2b citations ✔, E5.3 TOC ✔, E5.4 `export_markdown` ✔, E5.5 export profile `rich` (for mdq_reader R3) ✔ | | 0 |
| 6 Sources and policy (F16–F19) | done | E6.1 declarations and URL templates ✔, E6.2 JSON Pointer and types ✔, E6.3 URL/IP classification ✔, E6.4 policy ✔, E6.5 resolver, fake transport and snapshots ✔ | | 0 |
| 7 Packages and encryption (F20, F21) | done | E7.1 hostile-zip reader ✔, E7.2 manifest and `package_open` ✔, E7.3 age (X25519 + passphrase, pyrage-verified) ✔ | c04ca23 (E7.1), 1f8c87b (E7.2 + E5.2a fix), fd299f6 (E7.3) | 0 |
| 8 API, CLI, packaging (F25, F26) | done | E8.1a `compile`/`evaluate`, MemoryFS/DirectoryFS ✔, E8.1b variable files, bibliographies, snapshots, FX ✔, E8.1c PackageFS, allow_plaintext, `validate_sources`, `test_source` ✔, E8.2 exception hierarchy, py.typed + stubs (mypy --strict, stubtest), threads, memory ✔, E8.3 CLI (build/check/sources, exit codes, JSON schema) ✔, E8.4 wheel smoke test (3.12 and 3.14 arm64; matrix in CI) ✔, E8.1e calc provenance + unit catalogue API ✔, E8.1f `source_policy` API ✔, E8.1g `encrypt`/`decrypt`/`recipient_of` API ✔, E8.1h `outline` API ✔, E8.1i `bibliography` API ✔, E8.1j front-matter editor API ✔, E8.1k `variable_uses` API ✔, E8.1l condition report ✔, E8.1m embedding a package ✔, E8.1n referencing a package ✔, E8.1o variables of an embedded page ✔, E8.1p name map and kept missing links ✔ | c14db94 (E8.1a), fa0ede4 (E8.1b), bab1932 (E8.1c), 82ca2c3 (E8.2), ab1c658 (E8.3), d2de5d8 (E8.4) | 0 |
| Cross-cutting | in progress | sdist fix (`spec/units.tsv` in the sdist, wheel from sdist smoke-tested) ✔, rule ledger (172 rules) + 155 conformance fixtures + CLI parity ✔, ledger bugs fixed: reference links, block anchors, duplicate block IDs (G57, E8.1d) ✔, examples + generated cheatsheet (G59) ✔, CI (in progress), Rust coverage | 02070f9 (sdist), aa3c574 (ledger), c831a5b (G57) | 1.5 |
| **Total** | | | | **about 1.5** |

Measured pace: 30 commits on 2026-11-13 between 10:27 and 22:28, i.e. one feature cycle every 25–40 minutes. The remaining 1.5 sessions (CI and Rust coverage) are about 1–2 hours of work; CI adds wall-clock waiting (matrix runs take minutes, cibuildwheel wheels 30–60 minutes per round), so allow a few rounds if the first runs fail.

## Open decisions

- G10 resolved in G44 (CGNAT blocked)
- G16: ISO 4217 list or any 3-capital currency code. Current behaviour everywhere (lexer, declared units in E8.1b): any 3 capitals is a currency; a real ISO list would only narrow it
- G24 / G25: offered for veto
- Per-member encryption layout (spec gap 4): strict xfail in `test_e7_f73_age.py`
- MDZip (F22): deferred by the spec
- E7.1 (G47): case-insensitive name collisions rejected although the MDQ VFS is case-sensitive: offered for veto
- E7.2 (G48): spec conflict package.md `security: {network: deny, remote_imports: false}` vs G45 `network: request|none`; decided: accept both spellings (`deny` = `none`). Spec fix wanted
- E7.2 (G48): the package.md example manifest has `features: [core, rich]` without `package`, which our rule rejects (strict xfail). Fix the example or drop the rule
- E5.2a (G38): maths touching a backtick is now refused (MDQ_UNSUPPORTED_FEATURE): offered for veto
- E5.2a (G38): maths overlapping a code span (`` $`$` ``): Pandoc vs CommonMark, which wins? Current: maths (strict xfail)
- E7.3 (G49): RustCrypto primitives + own age format, host-supplied randomness, X25519 + passphrase (scrypt cap log2 N <= 20), explicit decrypt API: offered for veto
- E8.1a (G50): paragraphs merge across removed `:::if`/`:::for` fences; insert a blank line (loop-built lists become loose) or not? Strict xfail
- E3.4b (G31a): `{{calc.*}}` in a container attribute is refused (MDQ_UNSUPPORTED_FEATURE), and so is a variable whose text contains `{{` or control characters; attribute values have no `\{{` escape: offered for veto
- E8.1a: G26 escaper turns `7.5` / `-1.5` at a line start into `7\.5` / `\-1.5` (renders the same); narrow it to real list markers?
- E8.1a (G50): calc order, `document.*`/`variables` scope, imported frontmatter ignored, calc in quotes/lists refused: offered for veto
- G57: reference links, `<a id>` block anchors, absent targets link the file, slug reservation: offered for veto (heading anchors stay implicit 3.1 slugs)
- G56 findings still open: import-error line inside an included `:::if` (tied to G50); snapshot key has no date (does SRC-CACHE-KEY apply?); no namespace option for calc export collisions
- E8.3 (G54): CLI commands, exit codes 0-5, one JSON object per run, `-o` refuses every file read, `--input` typing: offered for veto
- E8.2 (G53): one exception class per code plus ReferenceFailure/SourceError families; compile holds the GIL (correct, not parallel): offered for veto
- E8.1c (G52): document requests compose most-restrictively across manifest and metadata files; `allow_plaintext` per call; `evaluate` of encrypted packages allowed: offered for veto
- E8.1b (G51): declarations before inputs, inputs for source variables refused, declared units checked up front, returned metadata has files loaded and declarations replaced: offered for veto

## Next

1. Cross-cutting, suggested order:
   a. ~~sdist fix~~ done.
   b. ~~Conformance fixtures and rule ledger~~ done.
   b2. ~~BUG-1..3 and the missing paths~~ done (G57); the `:::if` line waits for G50.
   c. CI (paused): local run green on 3.10-3.13; 3.9: stubtest misreads typing names imported into `mdq._api`/`mdq.cli` (fix or skip stubtest on 3.9). Then: test matrix 3.9-3.13, `HYPOTHESIS_PROFILE=ci`, cibuildwheel wheels for Linux/macOS/Windows, the wheel smoke test on each.
   d. Rust line coverage of `mdq-core` from the Python tests (target 95 %, uncovered lines reviewed).
2. The open decisions above (several need only your answer). G16 still open.
