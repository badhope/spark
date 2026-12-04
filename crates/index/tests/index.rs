use std::fs;
use std::path::PathBuf;

use spark_index::{index_repo, index_repo_cached, Options};

fn tmp(name: &str) -> PathBuf {
    let dir =
        std::env::temp_dir().join(format!("spark-index-test-{}-{}", std::process::id(), name));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn indexes_python_typescript_go_and_rust() {
    let dir = tmp("multi");
    fs::write(
        dir.join("a.py"),
        "def foo():\n    bar()\n\nclass C:\n    def m(self):\n        foo()\n",
    )
    .unwrap();
    fs::write(
        dir.join("b.ts"),
        "function hello() { world(); }\nclass Box { open() { hello(); } }\n",
    )
    .unwrap();
    fs::write(
        dir.join("c.go"),
        "package p\nfunc A() { B() }\ntype T struct{}\n",
    )
    .unwrap();
    fs::write(dir.join("d.rs"), "fn one() { two(); }\nstruct S;\n").unwrap();
    let index = index_repo(&dir, Options::default()).unwrap();
    assert_eq!(index.scanned_files, 4);
    let names: Vec<_> = index.symbols.iter().map(|s| s.name.as_str()).collect();
    for expected in [
        "foo", "C", "m", "hello", "Box", "open", "A", "T", "one", "S",
    ] {
        assert!(names.contains(&expected), "missing {expected} in {names:?}");
    }
    assert!(index
        .calls
        .iter()
        .any(|c| c.caller_name == "foo" && c.callee_name == "bar"));
    assert!(index
        .calls
        .iter()
        .any(|c| c.caller_name == "m" && c.callee_name == "foo"));
}

#[test]
fn skips_excluded_directories() {
    let dir = tmp("skip");
    fs::create_dir_all(dir.join("node_modules")).unwrap();
    fs::write(dir.join("node_modules/x.py"), "def hidden(): pass\n").unwrap();
    fs::write(dir.join("ok.py"), "def visible(): pass\n").unwrap();
    let index = index_repo(&dir, Options::default()).unwrap();
    assert_eq!(index.scanned_files, 1);
    assert!(index.symbols.iter().all(|s| s.name != "hidden"));
}


#[test]
fn incremental_cache_reuses_unchanged_files() {
    let dir = tmp("cache");
    fs::write(dir.join("a.py"), "def a(): pass\n").unwrap();
    let cache = dir.join("cache.json");
    let first = index_repo_cached(&dir, Options::default(), &cache).unwrap();
    assert_eq!(first.scanned_files, 1);
    let second = index_repo_cached(&dir, Options::default(), &cache).unwrap();
    assert_eq!(second.symbols.len(), first.symbols.len());
    fs::write(dir.join("a.py"), "def a():\n    pass\ndef b(): pass\n").unwrap();
    let third = index_repo_cached(&dir, Options::default(), &cache).unwrap();
    assert!(third.symbols.iter().any(|s| s.name == "b"));
}
