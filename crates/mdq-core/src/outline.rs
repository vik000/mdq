//! Block outline of one source file (E8.1h): the front matter, the container fences (`:::name`)
//! and the leaf blocks (paragraph, heading, code, HTML, thematic break), each with its lines and
//! character offsets in the file. For hosts that edit a document block by block: a host replaces
//! the text of one block by its offsets and leaves every other character as it was.
//!
//! Nothing is evaluated: no imports, variables or calc. The parts come from the same parsers the
//! compiler uses (frontmatter::split, containers::container_parse, blocks::parse), so a host never
//! parses MDQ itself.

use crate::blocks::{self, Kind};
use crate::containers::{self, Container};
use crate::diag::{Code, Diagnostic};
use crate::frontmatter;

const MAX_INPUT: usize = 16 * 1024 * 1024;

/// One block. Lines are 0-based (`end_line` exclusive); offsets are char (code point) indices
/// into the whole text, `end` exclusive and before the last line's terminator.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Block {
    /// "front_matter", "container", or a leaf kind ("paragraph", "heading", "code_fence",
    /// "code_indented", "html", "hr").
    pub kind: &'static str,
    pub first_line: usize,
    pub end_line: usize,
    pub start: usize,
    pub end: usize,
    /// Paragraphs and headings: the char ranges of the inline content on each line, without
    /// container prefixes (`> `, list indentation) or heading markers. Empty otherwise.
    pub segments: Vec<(usize, usize)>,
    /// Containers: the name and the attributes of the opening fence.
    pub name: Option<String>,
    pub attrs: Vec<(String, String)>,
    /// The index (in the outline) of the innermost container holding this block.
    pub parent: Option<usize>,
}

fn container_blocks(n: &Container, base: usize, ends: &[usize], out: &mut Vec<Block>) {
    let first_line = n.line as usize - 1;
    let end_line = n.close_line as usize; // 1-based close line = 0-based exclusive end
    out.push(Block {
        kind: "container",
        first_line,
        end_line,
        start: base + n.start,
        end: ends[end_line - 1],
        segments: Vec::new(),
        name: Some(n.name.clone()),
        attrs: n.attrs.clone(),
        parent: None,
    });
    for k in &n.children {
        container_blocks(k, base, ends, out);
    }
}

/// The blocks of `text` in source order (a container before the blocks inside it).
pub fn outline(text: &str) -> Result<Vec<Block>, Diagnostic> {
    if text.len() > MAX_INPUT {
        return Err(Diagnostic::new(Code::ResourceLimit, "input is larger than 16 MiB"));
    }
    let c: Vec<char> = text.chars().collect();
    let (starts, ends) = blocks::line_bounds(&c);
    let sp = frontmatter::split(text)?;
    let mut out: Vec<Block> = Vec::new();
    let body_line0 = sp.body_line as usize - 1; // 0-based line of the first body line
    if sp.frontmatter.is_some() && body_line0 > 0 {
        out.push(Block {
            kind: "front_matter",
            first_line: 0,
            end_line: body_line0,
            start: 0,
            end: ends[body_line0 - 1],
            segments: Vec::new(),
            name: None,
            attrs: Vec::new(),
            parent: None,
        });
    }
    // The body is a suffix of the text: its chars start where the text's remaining chars do.
    let base = c.len() - sp.body.chars().count();
    let roots = containers::container_parse(sp.body, sp.body_line)?;
    let mut fences: Vec<Block> = Vec::new();
    for r in &roots {
        container_blocks(r, base, &ends, &mut fences);
    }
    // Leaves: the body with every container fence line made blank (spaces), so a fence ends the
    // paragraph before it, as in the compiler, and every offset stays where it is.
    let mut body: Vec<char> = c[base..].to_vec();
    let mut blank = |line0: usize| {
        if line0 < starts.len() {
            for i in starts[line0]..ends[line0] {
                body[i - base] = ' ';
            }
        }
    };
    let mut fence_lines = Vec::new();
    collect_fence_lines(&roots, &mut fence_lines);
    for l in fence_lines {
        blank(l);
    }
    let (bstarts, bends) = blocks::line_bounds(&body);
    let leaves = blocks::parse(&body, &bstarts, &bends, sp.body_line)?;
    for leaf in leaves {
        let first_line = leaf.first_line + body_line0;
        let end_line = (leaf.end_line + body_line0).min(ends.len());
        if end_line <= first_line {
            continue;
        }
        let kind = match leaf.kind {
            Kind::Paragraph => "paragraph",
            Kind::Heading => "heading",
            Kind::CodeFence => "code_fence",
            Kind::CodeIndented => "code_indented",
            Kind::Html => "html",
            Kind::ThematicBreak => "hr",
        };
        fences.push(Block {
            kind,
            first_line,
            end_line,
            start: starts[first_line],
            end: ends[end_line - 1],
            segments: leaf.segments.iter().map(|&(a, b)| (a + base, b + base)).collect(),
            name: None,
            attrs: Vec::new(),
            parent: None,
        });
    }
    // Source order; a container comes before what it holds (it starts on an earlier line).
    fences.sort_by(|a, b| (a.first_line, b.end_line).cmp(&(b.first_line, a.end_line)));
    let offset = out.len();
    let mut open: Vec<(usize, usize)> = Vec::new(); // (index, end_line) of the containers around
    for (i, mut b) in fences.into_iter().enumerate() {
        while open.last().is_some_and(|&(_, end)| b.first_line >= end) {
            open.pop();
        }
        b.parent = open.last().map(|&(ix, _)| ix);
        if b.kind == "container" {
            open.push((offset + i, b.end_line));
        }
        out.push(b);
    }
    Ok(out)
}

/// 0-based lines of every opening and closing fence (container lines are 1-based).
fn collect_fence_lines(nodes: &[Container], out: &mut Vec<usize>) {
    for n in nodes {
        out.push(n.line as usize - 1);
        out.push(n.close_line as usize - 1);
        collect_fence_lines(&n.children, out);
    }
}
