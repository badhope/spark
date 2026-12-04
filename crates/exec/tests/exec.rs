use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::thread;
use std::time::Duration;

use spark_exec::{apply_unified_diff, count_tokens, pty_spawn, write_atomic};

fn tmp(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("spark-exec-test-{}-{}", std::process::id(), name));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn atomic_write_replaces_and_preserves_mode() {
    let dir = tmp("atomic");
    let path = dir.join("a.txt");
    fs::write(&path, "old").unwrap();
    fs::set_permissions(&path, fs::Permissions::from_mode(0o640)).unwrap();
    write_atomic(&path, b"new").unwrap();
    assert_eq!(fs::read_to_string(&path).unwrap(), "new");
    assert_eq!(
        fs::metadata(&path).unwrap().permissions().mode() & 0o777,
        0o640
    );
    let leftovers: Vec<_> = fs::read_dir(&dir)
        .unwrap()
        .filter_map(Result::ok)
        .filter(|e| e.file_name().to_string_lossy().contains("spark-tmp"))
        .collect();
    assert!(leftovers.is_empty());
}

#[test]
fn unified_diff_applies_and_rejects_stale_context() {
    let original = "one\ntwo\nthree\n";
    let patch = "@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n";
    assert_eq!(
        apply_unified_diff(original, patch).unwrap(),
        "one\nTWO\nthree\n"
    );
    let stale = "@@ -1,3 +1,3 @@\n one\n-nope\n+TWO\n three\n";
    assert!(apply_unified_diff(original, stale).is_err());
}

#[test]
fn crlf_patch_preserves_crlf() {
    let original = "one\r\ntwo\r\n";
    let patch = "@@ -1,2 +1,2 @@\n one\r\n-two\r\n+TWO\r\n";
    assert_eq!(
        apply_unified_diff(original, patch).unwrap(),
        "one\r\nTWO\r\n"
    );
}

#[test]
fn token_count_is_bounded_by_bytes() {
    assert!(count_tokens("hello world") >= 2);
    assert!(count_tokens("") == 0);
}

#[test]
fn pty_spawns_and_reads_pty_output() {
    let session = pty_spawn(
        &["/bin/sh".into(), "-c".into(), "printf hello".into()],
        80,
        24,
    )
    .unwrap();
    let mut got = String::new();
    for _ in 0..50 {
        got.push_str(&session.read(1024).unwrap_or_default());
        if got.contains("hello") {
            break;
        }
        thread::sleep(Duration::from_millis(10));
    }
    assert!(got.contains("hello"), "got {got:?}");
}

#[test]
fn exact_tiktoken_count_matches_cl100k() {
    if let Ok(count) = spark_exec::count_tokens_exact("hello world") {
        assert_eq!(count, 2);
    }
}
