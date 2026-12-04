//! spark-index: tree-sitter symbol/call index shared by all workers.

use std::collections::{BTreeSet, HashMap};
use std::fs;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use tree_sitter::{Language, Node, Parser, Query, QueryCursor};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Symbol {
    pub name: String,
    pub kind: String,
    pub path: String,
    pub line: usize,
    pub end_line: usize,
    pub qualname: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CallEdge {
    pub caller_name: String,
    pub caller_path: String,
    pub caller_line: usize,
    pub callee_name: String,
    pub call_line: usize,
    pub callee_path: String,
    pub callee_line: usize,
    pub callee_qualname: String,
    pub confidence: String,
    pub candidates: Vec<String>,
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct FileIndex {
    pub symbols: Vec<Symbol>,
    pub calls: Vec<CallEdge>,
    pub sha256: String,
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct RepoIndex {
    pub root: String,
    pub scanned_files: usize,
    pub skipped_files: usize,
    pub symbols: Vec<Symbol>,
    pub calls: Vec<CallEdge>,
}

#[derive(Debug, Clone, Copy)]
pub struct Options {
    pub max_files: usize,
    pub max_bytes: u64,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            max_files: 5000,
            max_bytes: 1_000_000,
        }
    }
}

fn language_for(ext: &str) -> Option<Language> {
    match ext {
        "py" | "pyi" => Some(tree_sitter_python::language()),
        "ts" => Some(tree_sitter_typescript::language_typescript()),
        "tsx" => Some(tree_sitter_typescript::language_tsx()),
        "js" | "jsx" | "mjs" | "cjs" => Some(tree_sitter_javascript::language()),
        "go" => Some(tree_sitter_go::language()),
        "rs" => Some(tree_sitter_rust::language()),
        _ => None,
    }
}

const DEF_QUERIES: &[&str] = &[
    "(function_definition name: (identifier) @name)",
    "(class_definition name: (identifier) @name)",
    "(function_declaration name: (identifier) @name)",
    "(class_declaration name: (identifier) @name)",
    "(class_declaration name: (type_identifier) @name)",
    "(method_definition name: (property_identifier) @name)",
    "(interface_declaration name: (type_identifier) @name)",
    "(type_alias_declaration name: (type_identifier) @name)",
    "(variable_declarator name: (identifier) @name)",
    "(method_declaration name: (field_identifier) @name)",
    "(type_declaration (type_spec name: (type_identifier) @name))",
    "(function_item name: (identifier) @name)",
    "(struct_item name: (type_identifier) @name)",
    "(enum_item name: (type_identifier) @name)",
    "(trait_item name: (type_identifier) @name)",
];

const CALL_QUERIES: &[&str] = &[
    "(call function: (identifier) @call)",
    "(call function: (attribute attribute: (identifier) @call))",
    "(call_expression function: (identifier) @call)",
    "(call_expression function: (member_expression property: (property_identifier) @call))",
    "(call_expression function: (selector_expression field: (field_identifier) @call))",
    "(call_expression function: (field_expression field: (field_identifier) @call))",
    "(call_expression function: (scoped_identifier name: (identifier) @call))",
];

fn text(source: &[u8], node: Node<'_>) -> String {
    String::from_utf8_lossy(&source[node.byte_range()]).into_owned()
}

fn is_function(kind: &str) -> bool {
    matches!(
        kind,
        "function_definition"
            | "function_declaration"
            | "method_definition"
            | "function_item"
            | "method_declaration"
            | "arrow_function"
    )
}

fn is_container(kind: &str) -> bool {
    matches!(
        kind,
        "class_definition"
            | "class_declaration"
            | "impl_item"
            | "struct_item"
            | "trait_item"
            | "interface_declaration"
            | "type_declaration"
    )
}

fn child_name(source: &[u8], node: Node<'_>) -> Option<String> {
    let name = node.child_by_field_name("name")?;
    let value = text(source, name);
    if value.is_empty() {
        None
    } else {
        Some(value)
    }
}

fn enclosing(
    node: Node<'_>,
    source: &[u8],
    predicate: fn(&str) -> bool,
) -> Option<(String, usize)> {
    let mut cursor = node.parent();
    while let Some(parent) = cursor {
        if predicate(parent.kind()) {
            if let Some(name) = child_name(source, parent) {
                return Some((name, parent.start_position().row + 1));
            }
        }
        cursor = parent.parent();
    }
    None
}

pub fn parse_source(path: &str, source: &[u8], ext: &str) -> Result<FileIndex, String> {
    let language = language_for(ext).ok_or_else(|| format!("unsupported extension: {ext}"))?;
    let mut parser = Parser::new();
    parser
        .set_language(&language)
        .map_err(|e| format!("set language: {e}"))?;
    let tree = parser
        .parse(source, None)
        .ok_or_else(|| "parser returned no tree".to_string())?;
    let root = tree.root_node();
    let mut symbols = Vec::new();
    let mut calls = Vec::new();
    for q in DEF_QUERIES {
        let Ok(query) = Query::new(&language, q) else {
            continue;
        };
        let mut cursor = QueryCursor::new();
        let mut matches = cursor.matches(&query, root, source);
        while let Some(m) = matches.next() {
            for capture in m.captures {
                if capture.index != 0 {
                    continue;
                }
                let node = capture.node;
                let name = text(source, node);
                if name.is_empty() {
                    continue;
                }
                let parent = node.parent();
                let kind = parent
                    .map(|p| p.kind().to_string())
                    .unwrap_or_else(|| "symbol".to_string());
                let container = parent
                    .map(|p| {
                        if is_container(p.kind()) {
                            child_name(source, p).or_else(|| {
                                enclosing(p, source, is_container).map(|(name, _)| name)
                            })
                        } else {
                            enclosing(p, source, is_container).map(|(name, _)| name)
                        }
                    })
                    .flatten();
                let qualname = container
                    .map(|prefix| format!("{prefix}.{name}"))
                    .unwrap_or_else(|| name.clone());
                symbols.push(Symbol {
                    name,
                    kind,
                    path: path.to_string(),
                    line: node.start_position().row + 1,
                    end_line: parent
                        .map(|p| p.end_position().row + 1)
                        .unwrap_or_else(|| node.end_position().row + 1),
                    qualname,
                });
            }
        }
    }
    for q in CALL_QUERIES {
        let Ok(query) = Query::new(&language, q) else {
            continue;
        };
        let mut cursor = QueryCursor::new();
        let mut matches = cursor.matches(&query, root, source);
        while let Some(m) = matches.next() {
            for capture in m.captures {
                if capture.index != 0 {
                    continue;
                }
                let node = capture.node;
                let callee = text(source, node);
                if callee.is_empty() {
                    continue;
                }
                let Some((caller, caller_line)) = enclosing(node, source, is_function) else {
                    continue;
                };
                calls.push(CallEdge {
                    caller_name: caller,
                    caller_path: path.to_string(),
                    caller_line,
                    callee_name: callee,
                    call_line: node.start_position().row + 1,
                    callee_path: String::new(),
                    callee_line: 0,
                    callee_qualname: String::new(),
                    confidence: "unresolved".to_string(),
                    candidates: Vec::new(),
                });
            }
        }
    }
    let sha256 = format!("{:x}", Sha256::digest(source));
    Ok(FileIndex {
        symbols,
        calls,
        sha256,
    })
}

fn skip_dir(name: &str) -> bool {
    matches!(
        name,
        "node_modules"
            | ".git"
            | ".hg"
            | ".svn"
            | "dist"
            | "build"
            | ".venv"
            | "venv"
            | "__pycache__"
            | ".mypy_cache"
            | ".ruff_cache"
            | ".pytest_cache"
            | "target"
            | "vendor"
            | "coverage"
            | ".next"
            | ".nuxt"
            | ".idea"
            | ".vscode"
    )
}

fn walk(root: &Path, options: Options, out: &mut Vec<(PathBuf, String)>, skipped: &mut usize) {
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else {
            *skipped += 1;
            continue;
        };
        let mut children = Vec::new();
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                if path
                    .file_name()
                    .and_then(|v| v.to_str())
                    .map(skip_dir)
                    .unwrap_or(false)
                {
                    continue;
                }
                children.push(path);
            } else if out.len() < options.max_files {
                let ext = path
                    .extension()
                    .and_then(|v| v.to_str())
                    .unwrap_or("")
                    .to_ascii_lowercase();
                if language_for(&ext).is_some() {
                    if let Ok(meta) = path.metadata() {
                        if meta.len() <= options.max_bytes {
                            out.push((path, ext));
                        } else {
                            *skipped += 1;
                        }
                    }
                }
            }
        }
        children.sort();
        stack.extend(children.into_iter().rev());
    }
}

fn sha256(source: &[u8]) -> String {
    format!("{:x}", Sha256::digest(source))
}

pub fn index_repo_cached(
    root: &Path,
    options: Options,
    cache_path: &Path,
) -> Result<RepoIndex, String> {
    #[derive(Default, Serialize, Deserialize)]
    struct Cache {
        files: HashMap<String, FileIndex>,
    }
    let cache: Cache = fs::read(cache_path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default();
    let mut next = Cache::default();
    let mut files = Vec::new();
    let mut skipped = 0usize;
    walk(root, options, &mut files, &mut skipped);
    let mut result = RepoIndex {
        root: root.to_string_lossy().into_owned(),
        scanned_files: 0,
        skipped_files: skipped,
        symbols: Vec::new(),
        calls: Vec::new(),
    };
    for (path, ext) in files {
        let Ok(source) = fs::read(&path) else {
            result.skipped_files += 1;
            continue;
        };
        let relative = path
            .strip_prefix(root)
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        let digest = sha256(&source);
        let entry = cache.files.get(&relative).filter(|v| v.sha256 == digest);
        let index = match entry {
            Some(index) => FileIndex {
                symbols: index.symbols.clone(),
                calls: index.calls.clone(),
                sha256: digest,
            },
            None => match parse_source(&relative, &source, &ext) {
                Ok(index) => index,
                Err(_) => {
                    result.skipped_files += 1;
                    continue;
                }
            },
        };
        result.scanned_files += 1;
        result.symbols.extend(index.symbols.clone());
        result.calls.extend(index.calls.clone());
        next.files.insert(relative, index);
    }
    if let Ok(bytes) = serde_json::to_vec(&next) {
        let _ = fs::write(cache_path, bytes);
    }
    resolve_calls(&mut result);
    Ok(result)
}

pub fn index_repo(root: &Path, options: Options) -> Result<RepoIndex, String> {
    let mut files = Vec::new();
    let mut skipped = 0usize;
    walk(root, options, &mut files, &mut skipped);
    let mut result = RepoIndex {
        root: root.to_string_lossy().into_owned(),
        scanned_files: 0,
        skipped_files: skipped,
        symbols: Vec::new(),
        calls: Vec::new(),
    };
    for (path, ext) in files {
        let Ok(source) = fs::read(&path) else {
            result.skipped_files += 1;
            continue;
        };
        let relative = path
            .strip_prefix(root)
            .unwrap_or(&path)
            .to_string_lossy()
            .replace('\\', "/");
        match parse_source(&relative, &source, &ext) {
            Ok(index) => {
                result.scanned_files += 1;
                result.symbols.extend(index.symbols);
                result.calls.extend(index.calls);
            }
            Err(_) => result.skipped_files += 1,
        }
    }
    resolve_calls(&mut result);
    Ok(result)
}

fn resolve_calls(index: &mut RepoIndex) {
    let mut by_name = HashMap::<String, Vec<(String, usize, String)>>::new();
    for symbol in &index.symbols {
        by_name.entry(symbol.name.clone()).or_default().push((
            symbol.path.clone(),
            symbol.line,
            symbol.qualname.clone(),
        ));
    }
    for call in &mut index.calls {
        let Some(candidates) = by_name.get(&call.callee_name) else {
            continue;
        };
        call.candidates = candidates
            .iter()
            .map(|v| format!("{}:{}:{}", v.0, v.1, v.2))
            .collect();
        let same_file: Vec<_> = candidates
            .iter()
            .filter(|v| v.0 == call.caller_path)
            .collect();
        let target = if same_file.len() == 1 {
            Some(same_file[0])
        } else if candidates.len() == 1 {
            Some(&candidates[0])
        } else {
            None
        };
        match target {
            Some(target) => {
                call.callee_path = target.0.clone();
                call.callee_line = target.1;
                call.callee_qualname = target.2.clone();
                call.confidence = if call.callee_path == call.caller_path {
                    "same_file".into()
                } else {
                    "unique".into()
                };
            }
            None => call.confidence = "ambiguous".into(),
        }
    }
}

pub fn extensions() -> BTreeSet<&'static str> {
    [
        "py", "pyi", "ts", "tsx", "js", "jsx", "mjs", "cjs", "go", "rs",
    ]
    .into_iter()
    .collect()
}
