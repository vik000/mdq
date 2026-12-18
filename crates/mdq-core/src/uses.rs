//! Variable uses of one source file (E8.1k): every place the file names a variable, with its
//! character offsets, for hosts that rename a variable or say where it is used. Nothing is
//! evaluated (no imports, metadata or calc results): the uses come from the same scanners the
//! compiler uses (frontmatter::split, containers::container_parse, vars::directives,
//! blocks::parse, calc::lexer/parser), so a host never parses MDQ itself.
//!
//! Kinds:
//! - "text": `{{name}}` in Markdown text (the span covers the dotted name, not the braces).
//! - "attribute": `{{name}}` inside a container attribute value (`:::note {title="{{name}}"}`).
//! - "condition": the variable named by `:::if {var="name" ...}` or `:::for {each="name" ...}`.
//! - "calc": a bare name in a ```calc expression that refers to a metadata variable.
//! - "calc_result": the name a ```calc line assigns; reported as `calc.<name>`.
//! - "calc_local": a bare name in a ```calc expression that refers to an earlier line of the same
//!   block; reported as `calc.<name>` (the result it reads).
//!
//! References to a `:::for` loop variable (`as="item"`, inside its body) are not uses of a
//! document variable and are left out. A malformed `{{`, container or calc block is an error, so
//! a host never acts on a partial list.

use crate::blocks::{self, Kind};
use crate::calc::lexer::{self, TokenKind};
use crate::calc::parser;
use crate::containers::{self, Container};
use crate::diag::{Code, Diagnostic};
use crate::frontmatter;
use crate::vars;

const MAX_INPUT: usize = 16 * 1024 * 1024;

type Res<T> = Result<T, Diagnostic>;

/// One use. `start`/`end` are char (code point) indices into the whole text, `end` exclusive;
/// `line`/`column` are 1-based (column in chars) and locate `start`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Use {
    pub kind: &'static str,
    pub name: String,
    pub start: usize,
    pub end: usize,
    pub line: u32,
    pub column: u32,
}

struct Walk<'t> {
    /// The whole text, its line starts, and where the body starts in it.
    c: &'t [char],
    starts: &'t [usize],
    base: usize,
    out: Vec<Use>,
    /// Loop variables in scope (innermost last).
    loops: Vec<String>,
}

impl Walk<'_> {
    /// 1-based line and column of the char at `pos` (an index into the whole text).
    fn at(&self, pos: usize) -> (u32, u32) {
        let idx = match self.starts.binary_search(&pos) {
            Ok(i) => i,
            Err(i) => i - 1,
        };
        (idx as u32 + 1, (pos - self.starts[idx]) as u32 + 1)
    }

    fn looped(&self, name: &str) -> bool {
        let first = name.split('.').next().unwrap_or(name);
        self.loops.iter().any(|l| l == first)
    }

    fn push(&mut self, kind: &'static str, name: String, start: usize, end: usize) {
        let (line, column) = self.at(start);
        self.out.push(Use { kind, name, start, end, line, column });
    }

    /// `{{name}}` uses in the body chars `a..b` (body-relative), interpolated as one piece.
    fn segment(&mut self, a: usize, b: usize) -> Res<()> {
        if a >= b {
            return Ok(());
        }
        let text: String = self.c[self.base + a..self.base + b].iter().collect();
        let (line, _) = self.at(self.base + a);
        for d in vars::directives(&text, line)? {
            let at = self.base + a + d.start; // the `{{`
            let start = at + name_offset(&self.c[at..], &d.name);
            let end = start + d.name.chars().count();
            if !self.looped(&d.name) {
                self.push("text", d.name, start, end);
            }
        }
        Ok(())
    }

    fn range(&mut self, a: usize, b: usize, nodes: &[Container]) -> Res<()> {
        let mut pos = a;
        for n in nodes {
            self.segment(pos, n.start)?;
            self.node(n)?;
            pos = n.end;
        }
        self.segment(pos, b)
    }

    fn node(&mut self, n: &Container) -> Res<()> {
        let values = attr_values(&self.c[self.base + n.start..self.base + n.body_start]);
        let origin = self.base + n.start;
        let abs = |i: usize| origin + i;
        if n.name == "if" || n.name == "for" {
            let key = if n.name == "if" { "var" } else { "each" };
            if let Some((_, val, map)) = values.iter().find(|(k, _, _)| k == key) {
                let named = !val.is_empty()
                    && val.split('.').all(|g| g.starts_with(|f: char| f.is_ascii_alphabetic() || f == '_')
                        && g.chars().all(|x| x.is_ascii_alphanumeric() || x == '_'));
                if named && !self.looped(val) {
                    let (s, e) = (abs(map[0]), abs(map[map.len() - 1]) + 1);
                    self.push("condition", val.clone(), s, e);
                }
            }
        } else {
            for (_, val, map) in &values {
                for (s, e, name) in attr_refs(val) {
                    if !self.looped(&name) {
                        let (s, e) = (abs(map[s]), abs(map[e - 1]) + 1);
                        self.push("attribute", name, s, e);
                    }
                }
            }
        }
        let loop_name = if n.name == "for" {
            values.iter().find(|(k, _, _)| k == "as").map(|(_, v, _)| v.clone())
        } else {
            None
        };
        if let Some(l) = &loop_name {
            self.loops.push(l.clone());
        }
        let r = self.range(n.body_start, n.body_end, &n.children);
        if loop_name.is_some() {
            self.loops.pop();
        }
        r
    }
}

/// Where the name starts in a directive's chars (`{{`, blanks, then the name).
fn name_offset(d: &[char], name: &str) -> usize {
    let mut i = 2;
    while i < d.len() && (d[i] == ' ' || d[i] == '\t') {
        i += 1;
    }
    debug_assert!(d[i..].iter().take(name.chars().count()).copied().eq(name.chars()));
    i
}

/// The attribute values of a container's opening fence line `head` (already checked by
/// container_parse): (key, value, the index in `head` of each char of the value).
fn attr_values(head: &[char]) -> Vec<(String, String, Vec<usize>)> {
    let mut out = Vec::new();
    let Some(open) = head.iter().position(|&ch| ch == '{') else {
        return out;
    };
    let e = head.len();
    let mut i = open + 1;
    loop {
        while i < e && (head[i] == ' ' || head[i] == '\t') {
            i += 1;
        }
        if i >= e || head[i] == '}' {
            return out;
        }
        let ks = i;
        while i < e && head[i] != '=' {
            i += 1;
        }
        let key: String = head[ks..i].iter().collect();
        i += 2; // `="`
        let mut val = String::new();
        let mut map = Vec::new();
        while i < e && head[i] != '"' {
            if head[i] == '\\' && i + 1 < e {
                i += 1;
            }
            val.push(head[i]);
            map.push(i);
            i += 1;
        }
        i += 1; // closing quote
        out.push((key, val, map));
    }
}

/// `{{name}}` references in one attribute value (well formed, as container_parse and the
/// compiler require): (start, end, name), indices into the value's chars, covering the name.
fn attr_refs(value: &str) -> Vec<(usize, usize, String)> {
    let c: Vec<char> = value.chars().collect();
    let b = c.len();
    let mut out = Vec::new();
    let mut i = 0;
    while i + 1 < b {
        if !(c[i] == '{' && c[i + 1] == '{') {
            i += 1;
            continue;
        }
        let mut j = i + 2;
        while j < b && (c[j] == ' ' || c[j] == '\t') {
            j += 1;
        }
        let s = j;
        while j < b && (c[j].is_ascii_alphanumeric() || c[j] == '_' || c[j] == '.') {
            j += 1;
        }
        let name: String = c[s..j].iter().collect();
        let mut k = j;
        while k < b && (c[k] == ' ' || c[k] == '\t') {
            k += 1;
        }
        if !name.is_empty() && k + 1 < b && c[k] == '}' && c[k + 1] == '}' {
            out.push((s, j, name));
            i = k + 2;
        } else {
            i += 2;
        }
    }
    out
}

/// The uses of ```calc blocks: the body with every container fence line blanked (as in the
/// outline), its code fences whose info string starts with `calc`.
fn calc_uses(w: &mut Walk, roots: &[Container], body_line: u32) -> Res<()> {
    let c = w.c;
    let base = w.base;
    let mut body: Vec<char> = c[base..].to_vec();
    let mut lines = Vec::new();
    fence_lines(roots, &mut lines);
    for l in lines {
        let l0 = l as usize - 1;
        if l0 < w.starts.len() {
            let end = w.starts.get(l0 + 1).copied().unwrap_or(c.len());
            for i in w.starts[l0]..end {
                if body[i - base] != '\n' && body[i - base] != '\r' {
                    body[i - base] = ' ';
                }
            }
        }
    }
    let (bs, be) = blocks::line_bounds(&body);
    for leaf in blocks::parse(&body, &bs, &be, body_line)? {
        if leaf.kind != Kind::CodeFence {
            continue;
        }
        let first: String = body[bs[leaf.first_line]..be[leaf.first_line]].iter().collect();
        let trimmed = first.trim_start_matches(' ');
        let indent = first.len() - trimmed.len();
        let fc = trimmed.chars().next().unwrap_or(' ');
        let (prefixed, after) = if indent <= 3 && (fc == '`' || fc == '~') {
            (false, trimmed)
        } else {
            let k = first.find(['`', '~']).unwrap_or(first.len());
            (true, &first[k..])
        };
        let fc = after.chars().next().unwrap_or('`');
        let run = after.chars().take_while(|&ch| ch == fc).count();
        if after[run..].split_whitespace().next() != Some("calc") {
            continue;
        }
        let line0 = body_line as usize - 1; // 0-based line of the body's first line in the text
        if prefixed {
            return Err(Diagnostic::new(Code::UnsupportedFeature, "calc blocks inside block quotes or list items are not supported")
                .at_position((leaf.first_line + line0) as u32 + 1, 1));
        }
        let last = leaf.end_line - 1;
        let close: String = body[bs[last]..be[last]].iter().collect();
        let ct = close.trim();
        let closed = last > leaf.first_line && ct.chars().all(|ch| ch == fc) && ct.chars().count() >= run;
        let (a, b) = (leaf.first_line + 1, if closed { last } else { leaf.end_line });
        let text = (a..b).map(|k| body[bs[k]..be[k]].iter().collect::<String>()).collect::<Vec<_>>().join("\n");
        let first_line = (a + line0) as u32 + 1;
        parser::parse_source(&text, first_line)?; // a malformed block is the compiler's error
        let mut assigned: Vec<String> = Vec::new();
        let tokens = lexer::tokenize(&text, first_line)?;
        let mut k = 0;
        while k < tokens.len() {
            let mut e = k;
            while e < tokens.len() && tokens[e].kind != TokenKind::Newline {
                e += 1;
            }
            let line = &tokens[k..e];
            let pos = |t: &lexer::Token| w.starts[t.line as usize - 1] + t.col as usize - 1;
            let assigns = line.len() >= 2 && line[0].kind == TokenKind::Ident && line[1].kind == TokenKind::Equals;
            let from = if assigns { 2 } else { 0 };
            let mut found = Vec::new();
            for t in &line[from..] {
                if t.kind == TokenKind::Ident {
                    let s = pos(t);
                    let local = assigned.contains(&t.text);
                    found.push((if local { "calc_local" } else { "calc" },
                                if local { format!("calc.{}", t.text) } else { t.text.clone() }, s, s + t.text.chars().count()));
                }
            }
            if assigns {
                let s = pos(&line[0]);
                w.push("calc_result", format!("calc.{}", line[0].text), s, s + line[0].text.chars().count());
                assigned.push(line[0].text.clone());
            }
            for (kind, name, s, e) in found {
                w.push(kind, name, s, e);
            }
            k = e + 1;
        }
    }
    Ok(())
}

/// 1-based lines of every opening and closing fence.
fn fence_lines(nodes: &[Container], out: &mut Vec<u32>) {
    for n in nodes {
        out.push(n.line);
        out.push(n.close_line);
        fence_lines(&n.children, out);
    }
}

/// Every use of a variable in `text` (one source file), in source order.
pub fn variable_uses(text: &str) -> Res<Vec<Use>> {
    if text.len() > MAX_INPUT {
        return Err(Diagnostic::new(Code::ResourceLimit, "input is larger than 16 MiB"));
    }
    let c: Vec<char> = text.chars().collect();
    let (starts, _ends) = blocks::line_bounds(&c);
    let sp = frontmatter::split(text)?;
    let base = c.len() - sp.body.chars().count();
    let roots = containers::container_parse(sp.body, sp.body_line)?;
    let mut w = Walk { c: &c, starts: &starts, base, out: Vec::new(), loops: Vec::new() };
    let body_len = c.len() - base;
    w.range(0, body_len, &roots)?;
    calc_uses(&mut w, &roots, sp.body_line)?;
    let mut out = w.out;
    out.sort_by_key(|u| (u.start, u.end));
    Ok(out)
}
