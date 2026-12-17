//! E8.1j Front-matter editor (for mdq_reader R18, Properties and sources).
//!
//! A host changes ONE key of a document's metadata and every other byte stays where it was:
//! comments, key order, quoting, blank lines and line ends. The host never writes YAML itself.
//!
//! * `read(text, kind)`: the metadata as the strict loader reads it (`{}` when there is none).
//! * `edit(text, kind, path, op)`: set, remove or rename the key at `path` (mapping keys from
//!   the root, e.g. `["variables", "price", "source", "url"]`) and return the new text.
//!
//! `kind` says what the text is: a Markdown document (the YAML is its front matter between `---`
//! lines) or a metadata file (`.meta.yaml`, `.mdq.yaml`, `manifest.yaml`: the whole text is YAML).
//!
//! How an edit works: the lines of the YAML are scanned for the key (block mappings only; the
//! strict loader has already checked the YAML), the lines of that one entry are replaced, and the
//! result is loaded again. The edit is returned only if the new YAML loads to exactly the old
//! mapping with that one change, and the Markdown body is unchanged; otherwise it is refused with
//! MDQ_METADATA_ERROR and the host is told to edit the YAML as source. A refusal never returns
//! half an edit.
//!
//! Layout rules:
//! * Setting a key that exists replaces its value in place; a comment at the end of its line stays.
//!   A string keeps the old value's quote style when it can.
//! * A new key goes after the last entry of its mapping, at that mapping's indentation (two spaces
//!   deeper than its parent when the mapping is empty). Missing parent mappings are created.
//! * A document with no front matter gets one at the top (`---` lines, the text's line ends).
//! * Removing the last key of a nested mapping leaves `key: {}`. Removing the last key of a front
//!   matter that has nothing else left (no comments, no blank lines) removes the `---` lines too,
//!   so setting a key on a document without front matter and removing it again gives back the
//!   exact bytes.
//! * Flow mappings (`{a: 1}`) are not edited inside: refused. An empty `{}` or a null parent
//!   becomes a block mapping when a key is set under it.

use crate::diag::{Code, Diagnostic};
use crate::frontmatter;
use crate::yaml::{self, Yaml};

type Res<T> = Result<T, Diagnostic>;

/// Largest text accepted (the same limit as `outline`).
const MAX_INPUT: usize = 16 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// A Markdown document: its YAML is the front matter.
    Markdown,
    /// A metadata file: the whole text is YAML.
    Yaml,
}

#[derive(Debug, Clone)]
pub enum Op {
    /// Set the key to this value (created with its missing parents when absent).
    Set(Yaml),
    /// Remove the key and its value.
    Remove,
    /// Give the key a new name; its value and position stay.
    Rename(String),
}

fn err(message: impl Into<String>) -> Diagnostic {
    Diagnostic::new(Code::MetadataError, message)
}

fn refuse(what: &str) -> Diagnostic {
    err(format!(
        "{what}; edit the YAML as source instead (nothing was changed)"
    ))
}

fn dotted(path: &[String]) -> String {
    path.join(".")
}

// ---------------------------------------------------------------------------------------------
// Lines and the YAML region
// ---------------------------------------------------------------------------------------------

/// The text split into lines that keep their terminators (`\n` or `\r\n`), so joining them gives
/// the text back exactly.
fn split_lines(text: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let mut start = 0;
    for (i, b) in text.bytes().enumerate() {
        if b == b'\n' {
            out.push(&text[start..=i]);
            start = i + 1;
        }
    }
    if start < text.len() {
        out.push(&text[start..]);
    }
    out
}

/// A line without its terminator.
fn body(line: &str) -> &str {
    let l = line.strip_suffix('\n').unwrap_or(line);
    l.strip_suffix('\r').unwrap_or(l)
}

fn indent(s: &str) -> usize {
    s.len() - s.trim_start_matches(' ').len()
}

/// Blank or a comment line.
fn is_blank_or_comment(s: &str) -> bool {
    let t = s.trim_start_matches([' ', '\t']);
    t.is_empty() || t.starts_with('#')
}

/// Where the YAML lines are: `lo..hi` (line indexes). `fenced` = Markdown front matter present.
struct Region {
    lo: usize,
    hi: usize,
    fenced: bool,
}

fn region(lines: &[&str], kind: Kind) -> Res<Option<Region>> {
    match kind {
        Kind::Yaml => Ok(Some(Region { lo: 0, hi: lines.len(), fenced: false })),
        Kind::Markdown => {
            if lines.is_empty() || !frontmatter::is_fence(body(lines[0])) {
                return Ok(None);
            }
            for (i, l) in lines.iter().enumerate().skip(1) {
                if frontmatter::is_fence(body(l)) {
                    return Ok(Some(Region { lo: 1, hi: i, fenced: true }));
                }
            }
            Err(err(
                "unterminated frontmatter: the `---` on line 1 has no closing `---` line",
            )
            .at_position(1, 1))
        }
    }
}

fn load_region(lines: &[&str], r: &Region) -> Res<Yaml> {
    let text: String = lines[r.lo..r.hi].concat();
    yaml::load(&text, true, r.lo as u32 + 1)
}

/// The text's line end: that of its first line, `\n` when it has none.
fn line_end(lines: &[&str]) -> &'static str {
    match lines.first() {
        Some(l) if l.ends_with("\r\n") => "\r\n",
        _ => "\n",
    }
}

// ---------------------------------------------------------------------------------------------
// Scanning block mappings
// ---------------------------------------------------------------------------------------------

/// A mapping entry's key on a line: the key, where its token starts and ends, and where the
/// text after its `:` starts (byte offsets in the line body).
struct KeyTok {
    key: String,
    start: usize,
    end: usize,
    after_colon: usize,
}

fn parse_key(s: &str, at: usize) -> Option<KeyTok> {
    let rest = &s[at..];
    let first = rest.chars().next()?;
    if matches!(first, '-' | '#' | '[' | '{' | '?' | '&' | '*' | '!' | '|' | '>') {
        // `-x: 1` is a plain key, a lone `-` or `- ` is a sequence entry.
        if first != '-' || rest.starts_with("- ") || rest == "-" {
            return None;
        }
    }
    let (key, tok_end) = if first == '\'' || first == '"' {
        let (k, used) = unquote(rest)?;
        (k, at + used)
    } else {
        let bytes = rest.as_bytes();
        let mut i = 0;
        let mut found = None;
        while i < bytes.len() {
            if bytes[i] == b':' && (i + 1 == bytes.len() || bytes[i + 1] == b' ' || bytes[i + 1] == b'\t') {
                found = Some(i);
                break;
            }
            i += 1;
        }
        let i = found?;
        (rest[..i].trim_end().to_string(), at + rest[..i].trim_end().len())
    };
    let after = &s[tok_end..];
    let spaces = after.len() - after.trim_start_matches([' ', '\t']).len();
    let after = &after[spaces..];
    if !after.starts_with(':') {
        return None;
    }
    let colon = tok_end + spaces;
    let next = s[colon + 1..].chars().next();
    if !matches!(next, None | Some(' ') | Some('\t')) {
        return None;
    }
    Some(KeyTok { key, start: at, end: tok_end, after_colon: colon + 1 })
}

/// A quoted scalar at the start of `s`: its value and the bytes it used. Enough of YAML's rules
/// to recognise keys; the loader is the judge of everything else.
fn unquote(s: &str) -> Option<(String, usize)> {
    let q = s.chars().next()?;
    let mut out = String::new();
    let mut it = s.char_indices().skip(1).peekable();
    while let Some((i, ch)) = it.next() {
        if q == '\'' {
            if ch == '\'' {
                if let Some(&(_, '\'')) = it.peek() {
                    it.next();
                    out.push('\'');
                    continue;
                }
                return Some((out, i + 1));
            }
            out.push(ch);
        } else if ch == '"' {
            return Some((out, i + 1));
        } else if ch == '\\' {
            let (_, e) = it.next()?;
            match e {
                'n' => out.push('\n'),
                't' => out.push('\t'),
                '"' => out.push('"'),
                '\\' => out.push('\\'),
                '/' => out.push('/'),
                ' ' => out.push(' '),
                _ => return None, // unusual escapes in keys: not matched, so the edit is refused
            }
        } else {
            out.push(ch);
        }
    }
    None
}

/// The text after a key's `:`: (value, comment with the spaces before it). Quotes are followed
/// so a `#` inside a quoted string is not a comment.
fn split_comment(rest: &str) -> (&str, &str) {
    let mut quote: Option<char> = None;
    let mut prev: Option<char> = None; // previous non-space character
    let mut prev_space = true;
    let mut chars = rest.char_indices().peekable();
    while let Some((i, ch)) = chars.next() {
        match quote {
            Some('\'') => {
                if ch == '\'' {
                    if let Some(&(_, '\'')) = chars.peek() {
                        chars.next();
                    } else {
                        quote = None;
                    }
                }
            }
            Some(_) => {
                if ch == '\\' {
                    chars.next();
                } else if ch == '"' {
                    quote = None;
                }
            }
            None => {
                if ch == '#' && prev_space {
                    let before = &rest[..i];
                    let comment_from = before.trim_end_matches([' ', '\t']).len();
                    return (before.trim_matches([' ', '\t']), &rest[comment_from..]);
                }
                if (ch == '\'' || ch == '"') && matches!(prev, None | Some('[') | Some('{') | Some(',') | Some(':')) {
                    quote = Some(ch);
                }
            }
        }
        prev_space = ch == ' ' || ch == '\t';
        if !prev_space {
            prev = Some(ch);
        }
    }
    (rest.trim_matches([' ', '\t']), "")
}

/// One entry of a block mapping: its key line, the key line's indentation, and where the entry's
/// lines end (exclusive): the key line, everything more indented after it (blank lines inside
/// included, blank lines at the end not), and a sequence written at the key's indentation.
#[derive(Debug, Clone, Copy)]
struct Entry {
    line: usize,
    indent: usize,
    end: usize,
}

fn entry_end(lines: &[&str], line: usize, k: usize, limit: usize, value_empty: bool) -> usize {
    let mut end = line + 1;
    let mut m = line + 1;
    while m < limit {
        let s = body(lines[m]);
        if s.trim().is_empty() {
            m += 1;
            continue;
        }
        let ind = indent(s);
        let t = &s[ind..];
        if ind > k || (ind == k && value_empty && !t.starts_with('#') && (t == "-" || t.starts_with("- "))) {
            end = m + 1;
            m += 1;
            continue;
        }
        break;
    }
    end
}

/// The entries of the block mapping on lines `a..b` (all at the indentation of its first
/// content line).
fn entries(lines: &[&str], a: usize, b: usize) -> Res<Vec<(String, Entry)>> {
    let mut out: Vec<(String, Entry)> = Vec::new();
    let mut ci: Option<usize> = None;
    let mut j = a;
    while j < b {
        let s = body(lines[j]);
        if is_blank_or_comment(s) || frontmatter::is_fence(s) {
            j += 1;
            continue;
        }
        let ind = indent(s);
        let want = *ci.get_or_insert(ind);
        if ind != want {
            return Err(refuse(&format!("line {} could not be read as a mapping entry", j + 1)));
        }
        let Some(tok) = parse_key(s, ind) else {
            return Err(refuse(&format!("line {} could not be read as a mapping entry", j + 1)));
        };
        let (value, _) = split_comment(&s[tok.after_colon..]);
        let end = entry_end(lines, j, ind, b, value.is_empty());
        out.push((tok.key, Entry { line: j, indent: ind, end }));
        j = end;
    }
    Ok(out)
}

fn map_get<'a>(node: &'a Yaml, key: &str) -> Option<&'a Yaml> {
    match node {
        Yaml::Map(es) => es.iter().find(|(k, _)| k == key).map(|(_, v)| v),
        _ => None,
    }
}

// ---------------------------------------------------------------------------------------------
// Writing YAML
// ---------------------------------------------------------------------------------------------

/// Load `k: <fragment>` alone and return the value: how the loader reads what we write.
fn reread(fragment_lines: &[String]) -> Res<Yaml> {
    let text = fragment_lines.join("\n") + "\n";
    let v = yaml::load(&text, true, 1)?;
    match v {
        Yaml::Map(mut es) if es.len() == 1 => Ok(es.remove(0).1),
        _ => Err(err("internal: a written value did not read back")),
    }
}

fn plain_ok(s: &str, flow: bool) -> bool {
    if s.is_empty() || s != s.trim() {
        return false;
    }
    let first = s.chars().next().unwrap_or(' ');
    if "-?:,[]{}#&*!|>'\"%@`~".contains(first) {
        return false;
    }
    if s.chars().any(|c| (c as u32) < 0x20 || (0x7f..=0x9f).contains(&(c as u32)) || c == '\u{feff}' || c == '\u{2028}' || c == '\u{2029}') {
        return false;
    }
    if s.contains(": ") || s.contains(" #") || s.ends_with(':') {
        return false;
    }
    if flow && s.chars().any(|c| ",[]{}".contains(c)) {
        return false;
    }
    // The loader must read it back as this very string (not a number, boolean or null).
    let probe = if flow { format!("k: [{s}]") } else { format!("k: {s}") };
    match reread(&[probe]) {
        Ok(Yaml::Str(back)) if !flow => back == s,
        Ok(Yaml::Seq(items)) if flow => items.len() == 1 && items[0] == Yaml::Str(s.to_string()),
        _ => false,
    }
}

fn single_ok(s: &str) -> bool {
    !s.chars().any(|c| (c as u32) < 0x20 || (0x7f..=0x9f).contains(&(c as u32)) || c == '\u{feff}' || c == '\u{fffe}' || c == '\u{ffff}')
}

fn single(s: &str) -> String {
    format!("'{}'", s.replace('\'', "''"))
}

fn double(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            '\r' => out.push_str("\\r"),
            c if (c as u32) < 0x20 || (0x7f..=0x9f).contains(&(c as u32)) => {
                out.push_str(&format!("\\x{:02X}", c as u32))
            }
            '\u{feff}' | '\u{fffe}' | '\u{ffff}' | '\u{2028}' | '\u{2029}' => {
                out.push_str(&format!("\\u{:04X}", c as u32))
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn emit_str(s: &str, hint: Option<char>, flow: bool) -> String {
    match hint {
        Some('\'') if single_ok(s) => return single(s),
        Some('"') => return double(s),
        _ => {}
    }
    if plain_ok(s, flow) {
        s.to_string()
    } else if single_ok(s) {
        single(s)
    } else {
        double(s)
    }
}

fn emit_key(k: &str) -> Res<String> {
    if k.is_empty() {
        return Err(err("a metadata key cannot be empty"));
    }
    let simple = k.chars().next().is_some_and(|c| c.is_alphabetic() || c == '_')
        && k.chars().all(|c| c.is_alphanumeric() || "_-./".contains(c));
    Ok(if simple { k.to_string() } else { emit_str(k, None, true) })
}

fn is_scalar(v: &Yaml) -> bool {
    !matches!(v, Yaml::Seq(_) | Yaml::Map(_))
}

fn emit_scalar(v: &Yaml, hint: Option<char>, flow: bool) -> Res<String> {
    Ok(match v {
        Yaml::Null => "null".into(),
        Yaml::Bool(b) => if *b { "true".into() } else { "false".into() },
        Yaml::Number(n) => {
            match reread(&[format!("k: {n}")]) {
                Ok(Yaml::Number(_)) => n.clone(),
                _ => return Err(err(format!("`{n}` is not a number YAML can hold"))),
            }
        }
        Yaml::Str(s) => emit_str(s, hint, flow),
        Yaml::Seq(items) => {
            let mut parts = Vec::new();
            for it in items {
                if !is_scalar(it) {
                    return Err(refuse("a list inside a list holds mappings or lists"));
                }
                parts.push(emit_scalar(it, None, true)?);
            }
            format!("[{}]", parts.join(", "))
        }
        Yaml::Map(es) if es.is_empty() => "{}".into(),
        Yaml::Map(_) => return Err(err("internal: a mapping is not a scalar")),
    })
}

/// A value under a key whose line is at indentation `k`: written on the key's line (`Some`), or
/// as lines below it (each with its indentation, no line end).
fn emit_value(v: &Yaml, k: usize, child: usize, hint: Option<char>) -> Res<(Option<String>, Vec<String>)> {
    match v {
        Yaml::Map(es) if !es.is_empty() => {
            let mut lines = Vec::new();
            for (key, val) in es {
                lines.extend(emit_entry(key, val, child, None)?);
            }
            Ok((None, lines))
        }
        Yaml::Seq(items) if items.iter().any(|i| !is_scalar(i)) => {
            let pad = " ".repeat(child);
            let mut lines = Vec::new();
            for it in items {
                match it {
                    Yaml::Map(es) if !es.is_empty() => {
                        let mut first = true;
                        for (key, val) in es {
                            let mut ls = emit_entry(key, val, child + 2, None)?;
                            if first {
                                ls[0] = format!("{pad}- {}", &ls[0][child + 2..]);
                                first = false;
                            }
                            lines.extend(ls);
                        }
                    }
                    other => lines.push(format!("{pad}- {}", emit_scalar(other, None, false)?)),
                }
            }
            let _ = k;
            Ok((None, lines))
        }
        other => Ok((Some(emit_scalar(other, hint, false)?), Vec::new())),
    }
}

/// `key: value` at indentation `ind`, as lines without line ends.
fn emit_entry(key: &str, v: &Yaml, ind: usize, hint: Option<char>) -> Res<Vec<String>> {
    let pad = " ".repeat(ind);
    let k = emit_key(key)?;
    let (inline, below) = emit_value(v, ind, ind + 2, hint)?;
    let mut lines = vec![match inline {
        Some(x) => format!("{pad}{k}: {x}"),
        None => format!("{pad}{k}:"),
    }];
    lines.extend(below);
    Ok(lines)
}

/// The value as the loader will read it back (numbers in canonical form), so the expected
/// mapping can be compared with the edited file.
fn canonical(v: &Yaml) -> Res<Yaml> {
    reread(&emit_entry("k", v, 0, None)?)
}

// ---------------------------------------------------------------------------------------------
// The expected mapping after an edit
// ---------------------------------------------------------------------------------------------

fn tree_set(node: &mut Yaml, path: &[String], v: Yaml) {
    if matches!(node, Yaml::Null) {
        *node = Yaml::Map(Vec::new());
    }
    let Yaml::Map(es) = node else { return };
    let (head, rest) = (&path[0], &path[1..]);
    let pos = es.iter().position(|(k, _)| k == head);
    if rest.is_empty() {
        match pos {
            Some(i) => es[i].1 = v,
            None => es.push((head.clone(), v)),
        }
    } else {
        let i = match pos {
            Some(i) => i,
            None => {
                es.push((head.clone(), Yaml::Map(Vec::new())));
                es.len() - 1
            }
        };
        tree_set(&mut es[i].1, rest, v);
    }
}

fn tree_child<'a>(node: &'a mut Yaml, path: &[String]) -> Option<&'a mut Vec<(String, Yaml)>> {
    let Yaml::Map(es) = node else { return None };
    if path.is_empty() {
        return Some(es);
    }
    let i = es.iter().position(|(k, _)| k == &path[0])?;
    tree_child(&mut es[i].1, &path[1..])
}

// ---------------------------------------------------------------------------------------------
// The edit
// ---------------------------------------------------------------------------------------------

/// The metadata of `text`: a mapping, `{}` when the document has no front matter.
pub fn read(text: &str, kind: Kind) -> Res<Yaml> {
    if text.len() > MAX_INPUT {
        return Err(Diagnostic::new(Code::ResourceLimit, "input is larger than 16 MiB"));
    }
    let t = text.strip_prefix('\u{feff}').unwrap_or(text);
    let lines = split_lines(t);
    match region(&lines, kind)? {
        None => Ok(Yaml::Map(Vec::new())),
        Some(r) => load_region(&lines, &r),
    }
}

/// Where the key path ends up: the entry when it exists, or the deepest existing parent.
enum Found {
    /// The key exists: its entry, and the indentation of its parent mapping's entries.
    Key(Entry),
    /// `path[missing..]` does not exist; `parent` is the entry holding the missing key (`None`:
    /// the root), and `kids` are the parent's entries.
    Missing { missing: usize, parent: Option<Entry>, kids: Vec<(String, Entry)> },
}

fn locate(lines: &[&str], r: &Region, root: &Yaml, path: &[String]) -> Res<Found> {
    let (mut a, mut b) = (r.lo, r.hi);
    let mut node = root;
    let mut parent: Option<Entry> = None;
    for (i, seg) in path.iter().enumerate() {
        match node {
            Yaml::Map(_) | Yaml::Null => {}
            other => {
                return Err(err(format!(
                    "`{}` is {}, not a mapping, so it cannot hold `{seg}`",
                    dotted(&path[..i]),
                    other.kind()
                )))
            }
        }
        // A parent written on one line (`a: {x: 1}`, `a: {}`, `a:` / `a: null`) has no lines to scan.
        let kids = if let Some(p) = parent {
            let s = body(lines[p.line]);
            let tok = parse_key(s, p.indent).ok_or_else(|| refuse("a key line could not be read"))?;
            let (value, _) = split_comment(&s[tok.after_colon..]);
            if !value.is_empty() {
                match map_get(node, seg) {
                    Some(_) => return Err(refuse(&format!("`{}` is written on one line (a flow mapping)", dotted(&path[..i])))),
                    None => {
                        if !matches!(node, Yaml::Null) && !matches!(node, Yaml::Map(es) if es.is_empty()) {
                            return Err(refuse(&format!("`{}` is written on one line (a flow mapping)", dotted(&path[..i]))));
                        }
                    }
                }
                Vec::new()
            } else {
                entries(lines, p.line + 1, p.end)?
            }
        } else {
            entries(lines, a, b)?
        };
        let in_tree = map_get(node, seg);
        let in_text = kids.iter().find(|(k, _)| k == seg).map(|(_, e)| *e);
        match (in_tree, in_text) {
            (Some(v), Some(e)) => {
                if i + 1 == path.len() {
                    return Ok(Found::Key(e));
                }
                node = v;
                parent = Some(e);
                a = e.line + 1;
                b = e.end;
            }
            (None, None) => return Ok(Found::Missing { missing: i, parent, kids }),
            _ => return Err(refuse(&format!("`{}` could not be found safely in the text", dotted(&path[..=i])))),
        }
    }
    let _ = (a, b);
    Err(err("a metadata key path cannot be empty"))
}

/// The quote character of a value written as a quoted scalar.
fn quote_hint(value: &str) -> Option<char> {
    match value.chars().next() {
        Some(c @ ('\'' | '"')) => Some(c),
        _ => None,
    }
}

/// Edit one key and return the new text, or refuse with MDQ_METADATA_ERROR.
pub fn edit(text: &str, kind: Kind, path: &[String], op: &Op) -> Res<String> {
    if text.len() > MAX_INPUT {
        return Err(Diagnostic::new(Code::ResourceLimit, "input is larger than 16 MiB"));
    }
    if path.is_empty() {
        return Err(err("a metadata key path cannot be empty"));
    }
    for seg in path {
        emit_key(seg)?;
    }
    let (bom, t) = match text.strip_prefix('\u{feff}') {
        Some(rest) => ("\u{feff}", rest),
        None => ("", text),
    };
    let lines = split_lines(t);
    let nl = line_end(&lines);
    let reg = region(&lines, kind)?;
    let old = match &reg {
        Some(r) => load_region(&lines, r)?,
        None => Yaml::Map(Vec::new()),
    };
    // The YAML region as it will be edited: a missing front matter is an empty one at the top.
    let (mut out, r): (Vec<String>, Region) = match reg {
        Some(r) => (lines.iter().map(|s| s.to_string()).collect(), r),
        None => {
            let mut v = vec![format!("---{nl}"), format!("---{nl}")];
            v.extend(lines.iter().map(|s| s.to_string()));
            (v, Region { lo: 1, hi: 1, fenced: true })
        }
    };
    let view: Vec<&str> = out.iter().map(|s| s.as_str()).collect();
    let found = locate(&view, &r, &old, path)?;
    let mut expected = old.clone();
    let with_nl = |ls: Vec<String>| -> Vec<String> { ls.into_iter().map(|l| l + nl).collect() };

    let (from, to, new_lines): (usize, usize, Vec<String>) = match (op, found) {
        (Op::Set(v), Found::Key(e)) => {
            let leaf = canonical(v)?;
            tree_set(&mut expected, path, leaf);
            let s = body(view[e.line]);
            let tok = parse_key(s, e.indent).ok_or_else(|| refuse("a key line could not be read"))?;
            let (value, comment) = split_comment(&s[tok.after_colon..]);
            // Children keep their old indentation when the old value had block lines.
            let old_child = (e.line + 1..e.end)
                .map(|j| body(view[j]))
                .find(|l| !is_blank_or_comment(l))
                .map(indent)
                .filter(|&c| c > e.indent)
                .unwrap_or(e.indent + 2);
            let (inline, below) = emit_value(v, e.indent, old_child, quote_hint(value))?;
            let head = &s[..tok.after_colon];
            let mut ls = vec![match inline {
                Some(x) => format!("{head} {x}{comment}"),
                None => format!("{head}{comment}"),
            }];
            ls.extend(below);
            (e.line, e.end, with_nl(ls))
        }
        (Op::Set(v), Found::Missing { missing, parent, kids }) => {
            let leaf = canonical(v)?;
            tree_set(&mut expected, path, leaf.clone());
            // The new entry: path[missing] holding the rest of the path, then the value.
            let mut value = v.clone();
            for seg in path[missing + 1..].iter().rev() {
                value = Yaml::Map(vec![(seg.clone(), value)]);
            }
            match (parent, kids.last()) {
                (_, Some((_, last))) => {
                    let ls = emit_entry(&path[missing], &value, last.indent, None)?;
                    (last.end, last.end, with_nl(ls))
                }
                (None, None) => {
                    let ls = emit_entry(&path[missing], &value, 0, None)?;
                    (r.hi, r.hi, with_nl(ls))
                }
                (Some(p), None) => {
                    // An empty or null parent becomes a block mapping: its line keeps the key and the
                    // comment, the value (`{}`, `null`, `~` or nothing) goes.
                    let s = body(view[p.line]);
                    let tok = parse_key(s, p.indent).ok_or_else(|| refuse("a key line could not be read"))?;
                    let (_, comment) = split_comment(&s[tok.after_colon..]);
                    let mut ls = vec![format!("{}{comment}", &s[..tok.after_colon])];
                    ls.extend(emit_entry(&path[missing], &value, p.indent + 2, None)?);
                    (p.line, p.line + 1, with_nl(ls))
                }
            }
        }
        (Op::Remove, Found::Key(e)) => {
            let parent_path = &path[..path.len() - 1];
            let leaf = &path[path.len() - 1];
            if let Some(es) = tree_child(&mut expected, parent_path) {
                es.retain(|(k, _)| k != leaf);
            }
            // The parent's other entries: when none is left, a nested parent becomes `key: {}`.
            let left = match tree_child(&mut old.clone(), parent_path) {
                Some(es) => es.len() - 1,
                None => 0,
            };
            if left == 0 && !parent_path.is_empty() {
                let Found::Key(p) = locate(&view, &r, &old, parent_path)? else {
                    return Err(refuse("the parent key could not be found"));
                };
                let s = body(view[p.line]);
                let tok = parse_key(s, p.indent).ok_or_else(|| refuse("a key line could not be read"))?;
                let (_, comment) = split_comment(&s[tok.after_colon..]);
                // Remove the entry's lines; the parent's line gets `{}`.
                let mut ls = vec![format!("{} {{}}{comment}{nl}", &s[..tok.after_colon])];
                ls.extend((p.line + 1..e.line).map(|j| view[j].to_string()));
                ls.extend((e.end..p.end).map(|j| view[j].to_string()));
                (p.line, p.end, ls)
            } else {
                (e.line, e.end, Vec::new())
            }
        }
        (Op::Rename(new), Found::Key(e)) => {
            let parent_path = &path[..path.len() - 1];
            let leaf = &path[path.len() - 1];
            if new == leaf {
                return Ok(text.to_string());
            }
            let k = emit_key(new)?;
            match tree_child(&mut expected, parent_path) {
                Some(es) => {
                    if es.iter().any(|(k2, _)| k2 == new) {
                        return Err(err(format!(
                            "`{}` already exists; remove it first",
                            dotted(&[parent_path, &[new.clone()]].concat())
                        )));
                    }
                    for (k2, _) in es.iter_mut() {
                        if k2 == leaf {
                            *k2 = new.clone();
                        }
                    }
                }
                None => return Err(refuse("the parent key could not be found")),
            }
            let s = body(view[e.line]);
            let tok = parse_key(s, e.indent).ok_or_else(|| refuse("a key line could not be read"))?;
            let line = format!("{}{k}{}{}", &s[..tok.start], &s[tok.end..], &view[e.line][s.len()..]);
            (e.line, e.line + 1, vec![line])
        }
        (_, Found::Missing { .. }) => {
            return Err(err(format!("there is no metadata key `{}`", dotted(path))));
        }
    };
    // A line without a line end (the last line of a file) keeps having none when it is replaced.
    let mut new_lines = new_lines;
    if to > from && to == out.len() && !out[to - 1].ends_with('\n') {
        if let Some(last) = new_lines.last_mut() {
            while last.ends_with('\n') || last.ends_with('\r') {
                last.pop();
            }
        }
    } else if from == to && from == out.len() && from > 0 && !out[from - 1].ends_with('\n') {
        // Appending after a last line that has no line end: give it one.
        out[from - 1].push_str(nl);
        if let Some(last) = new_lines.last_mut() {
            while last.ends_with('\n') || last.ends_with('\r') {
                last.pop();
            }
        }
    }
    out.splice(from..to, new_lines);
    // A front matter left with nothing in it goes, fences and all.
    if r.fenced && kind == Kind::Markdown {
        let close = out.iter().skip(1).position(|l| frontmatter::is_fence(body(l))).map(|i| i + 1);
        if close == Some(1) && matches!(&expected, Yaml::Map(es) if es.is_empty()) {
            out.drain(0..2);
        }
    }
    let new_text: String = out.concat();
    verify(t, &new_text, kind, &expected)?;
    Ok(format!("{bom}{new_text}"))
}

/// The edited text must load to `expected`, and a document's body must be unchanged.
fn verify(old: &str, new: &str, kind: Kind, expected: &Yaml) -> Res<()> {
    let lines = split_lines(new);
    let got = match region(&lines, kind).map_err(|_| refuse("the edit broke the front matter"))? {
        Some(r) => load_region(&lines, &r).map_err(|d| refuse(&format!("the edit would not load ({})", d.message)))?,
        None => Yaml::Map(Vec::new()),
    };
    if &got != expected {
        return Err(refuse("the edit could not be made safely"));
    }
    if kind == Kind::Markdown {
        let a = frontmatter::split(old).map(|s| s.body.to_string());
        let b = frontmatter::split(new).map(|s| s.body.to_string());
        if a.ok() != b.ok() {
            return Err(refuse("the edit would change the document body"));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(s: &str) -> Vec<String> {
        s.split('.').map(String::from).collect()
    }

    #[test]
    fn set_then_remove_on_a_bare_document_is_exact() {
        let t = "# Hi\n\nBody\n";
        let a = edit(t, Kind::Markdown, &p("title"), &Op::Set(Yaml::Str("X".into()))).unwrap();
        assert_eq!(a, "---\ntitle: X\n---\n# Hi\n\nBody\n");
        let b = edit(&a, Kind::Markdown, &p("title"), &Op::Remove).unwrap();
        assert_eq!(b, t);
    }

    #[test]
    fn comment_and_quotes_survive() {
        let t = "---\ntitle: 'Old'  # the title\nlang: en\n---\nx\n";
        let a = edit(t, Kind::Markdown, &p("title"), &Op::Set(Yaml::Str("New one".into()))).unwrap();
        assert_eq!(a, "---\ntitle: 'New one'  # the title\nlang: en\n---\nx\n");
    }
}
