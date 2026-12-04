use spark_exec::sandbox_run;
use std::fs;
use std::path::PathBuf;

fn tmp(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("spark-sbx-{}-{}", std::process::id(), name));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn sandbox_runs_basic_command() {
    let dir = tmp("basic");
    let out = sandbox_run(
        &["/bin/sh".into(), "-c".into(), "echo hi".into()],
        &dir,
        &dir,
    )
    .unwrap();
    assert_eq!(out.status, 0, "{out:?}");
    assert!(out.stdout.contains("hi"));
}

#[test]
fn sandbox_denies_write_outside_root() {
    let dir = tmp("write");
    let outside = dir.parent().unwrap().join("spark-outside.txt");
    let _ = fs::remove_file(&outside);
    let out = sandbox_run(
        &[
            "/bin/sh".into(),
            "-c".into(),
            format!("echo bad > {}", outside.display()),
        ],
        &dir,
        &dir,
    )
    .unwrap();
    assert_ne!(out.status, 0, "{out:?}");
    assert!(!outside.exists());
}

#[test]
fn sandbox_denies_network_socket() {
    let dir = tmp("net");
    let out = sandbox_run(
        &[
            "/bin/sh".into(),
            "-c".into(),
            "python3 -c 'import socket; socket.socket()'".into(),
        ],
        &dir,
        &dir,
    )
    .unwrap();
    assert_ne!(out.status, 0, "{out:?}");
    assert!(
        out.stderr.contains("Operation not permitted")
            || out.stderr.contains("Permission")
            || out.stderr.contains("EPERM"),
        "unexpected sandbox output: {out:?}"
    );
}

#[test]
fn sandbox_denies_symlink_escape_for_write() {
    let dir = tmp("symlink");
    let outside = dir.parent().unwrap().join("spark-symlink-target.txt");
    let _ = fs::remove_file(&outside);
    std::os::unix::fs::symlink(&outside, dir.join("link")).unwrap();
    let out = sandbox_run(
        &["/bin/sh".into(), "-c".into(), "echo bad > link".into()],
        &dir,
        &dir,
    )
    .unwrap();
    assert_ne!(out.status, 0, "{out:?}");
    assert!(!outside.exists());
}
