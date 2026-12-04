//! spark-exec: the narrow Rust execution primitive used by Spark workers.
//!
//! The binary speaks newline-delimited JSON-RPC over a Unix socket. It owns no
//! business policy: callers pass absolute paths and argv; this crate only
//! performs the mechanical operation and reports a structured result.

use std::collections::HashMap;
use std::ffi::CString;
use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::io::RawFd;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

static TEMP_SEQ: AtomicU64 = AtomicU64::new(0);

#[derive(Debug)]
pub struct PatchError(pub String);

impl std::fmt::Display for PatchError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for PatchError {}

pub fn write_atomic(path: &Path, content: &[u8]) -> io::Result<()> {
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent)?;
    let name = path
        .file_name()
        .and_then(|v| v.to_str())
        .unwrap_or("spark-file");
    let mode = fs::metadata(path).ok().map(|m| m.permissions().mode());
    let seq = TEMP_SEQ.fetch_add(1, Ordering::Relaxed);
    let temp = parent.join(format!(".{name}.spark-tmp-{}-{seq}", std::process::id()));
    let result = (|| {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temp)?;
        file.write_all(content)?;
        file.sync_all()?;
        if let Some(mode) = mode {
            fs::set_permissions(&temp, fs::Permissions::from_mode(mode))?;
        }
        fs::rename(&temp, path)?;
        if let Ok(dir) = OpenOptions::new().read(true).open(parent) {
            let _ = dir.sync_all();
        }
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temp);
    }
    result
}

/// Apply a unified diff. Context lines and removals must match exactly (after
/// line-ending normalisation); a stale patch fails instead of guessing.
pub fn apply_unified_diff(original: &str, patch: &str) -> Result<String, PatchError> {
    let newline = if original.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let old_lines: Vec<&str> = original.split_inclusive('\n').collect();
    let patch_lines: Vec<&str> = patch.lines().collect();
    let mut out = String::new();
    let mut cursor = 0usize;
    let mut i = 0usize;
    let mut hunks = 0usize;
    while i < patch_lines.len() {
        let line = patch_lines[i].trim_end_matches('\r');
        if !line.starts_with("@@") {
            i += 1;
            continue;
        }
        hunks += 1;
        let (old_start, old_count) = parse_hunk_header(line)?;
        let target = if old_count == 0 {
            old_start
        } else {
            old_start.saturating_sub(1)
        };
        if target < cursor || target > old_lines.len() {
            return Err(PatchError(format!("hunk target out of range: {old_start}")));
        }
        while cursor < target {
            out.push_str(old_lines[cursor]);
            cursor += 1;
        }
        i += 1;
        let mut consumed = 0usize;
        while i < patch_lines.len() && !patch_lines[i].starts_with("@@") {
            let raw = patch_lines[i].trim_end_matches('\r');
            if raw.starts_with("---")
                || raw.starts_with("+++")
                || raw == "\\ No newline at end of file"
            {
                i += 1;
                continue;
            }
            let (tag, body) = if raw.is_empty() {
                (' ', "")
            } else {
                (raw.chars().next().unwrap_or(' '), &raw[1..])
            };
            match tag {
                ' ' => {
                    let actual = old_lines
                        .get(cursor)
                        .map(|v| v.trim_end_matches(['\r', '\n']))
                        .unwrap_or("");
                    if actual != body {
                        return Err(PatchError(format!(
                            "context mismatch at line {}: expected {:?}, got {:?}",
                            cursor + 1,
                            body,
                            actual
                        )));
                    }
                    out.push_str(old_lines[cursor]);
                    cursor += 1;
                    consumed += 1;
                }
                '-' => {
                    let actual = old_lines
                        .get(cursor)
                        .map(|v| v.trim_end_matches(['\r', '\n']))
                        .unwrap_or("");
                    if actual != body {
                        return Err(PatchError(format!(
                            "removal mismatch at line {}: expected {:?}, got {:?}",
                            cursor + 1,
                            body,
                            actual
                        )));
                    }
                    cursor += 1;
                    consumed += 1;
                }
                '+' => {
                    out.push_str(body);
                    out.push_str(newline);
                }
                _ => {}
            }
            i += 1;
        }
        if consumed != old_count {
            return Err(PatchError(format!(
                "hunk expected {old_count} old lines, consumed {consumed}"
            )));
        }
    }
    if hunks == 0 {
        return Err(PatchError("patch contains no hunks".into()));
    }
    while cursor < old_lines.len() {
        out.push_str(old_lines[cursor]);
        cursor += 1;
    }
    Ok(out)
}

fn parse_hunk_header(line: &str) -> Result<(usize, usize), PatchError> {
    let inner = line
        .strip_prefix("@@ -")
        .and_then(|v| v.split(" @@").next())
        .ok_or_else(|| PatchError(format!("bad hunk header: {line}")))?;
    let mut parts = inner.split(' ');
    let old = parts.next().unwrap_or("");
    let _new = parts.next().unwrap_or("");
    let mut nums = old.split(',');
    let start = nums
        .next()
        .and_then(|v| v.parse::<usize>().ok())
        .ok_or_else(|| PatchError(format!("bad old start: {line}")))?;
    let count = nums
        .next()
        .and_then(|v| v.parse::<usize>().ok())
        .unwrap_or(1);
    Ok((start, count))
}

static BPE: OnceLock<Result<tiktoken_rs::CoreBPE, String>> = OnceLock::new();

pub fn count_tokens_exact(text: &str) -> Result<usize, String> {
    let bpe =
        BPE.get_or_init(|| tiktoken_rs::cl100k_base().map_err(|e| format!("tiktoken init: {e}")));
    match bpe {
        Ok(bpe) => Ok(bpe.encode_with_special_tokens(text).len()),
        Err(err) => Err(err.clone()),
    }
}

pub fn count_tokens(text: &str) -> usize {
    // Conservative approximation for admission/quota checks. Exact BPE
    // counting lives in the Python tokenizer path until the BPE asset is
    // vendored; this primitive must never block a request on I/O.
    let mut count = 0usize;
    let mut word = false;
    for ch in text.chars() {
        if ch.is_alphanumeric() || ch == '_' {
            if !word {
                count += 1;
                word = true;
            }
        } else {
            word = false;
            if !ch.is_whitespace() {
                count += 1;
            }
        }
    }
    count.max((text.len() + 3) / 4)
}

pub struct PtySession {
    pub pid: libc::pid_t,
    pub master: RawFd,
}

impl Drop for PtySession {
    fn drop(&mut self) {
        unsafe {
            libc::close(self.master);
            libc::kill(self.pid, libc::SIGHUP);
        }
    }
}

pub fn pty_spawn(argv: &[String], cols: u16, rows: u16) -> io::Result<PtySession> {
    if argv.is_empty() {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "empty argv"));
    }
    let mut master: RawFd = -1;
    let mut slave: RawFd = -1;
    let mut winsize = libc::winsize {
        ws_row: rows,
        ws_col: cols,
        ws_xpixel: 0,
        ws_ypixel: 0,
    };
    let rc = unsafe {
        libc::openpty(
            &mut master,
            &mut slave,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            &mut winsize,
        )
    };
    if rc != 0 {
        return Err(io::Error::last_os_error());
    }
    let pid = unsafe { libc::fork() };
    if pid < 0 {
        unsafe {
            libc::close(master);
            libc::close(slave);
        }
        return Err(io::Error::last_os_error());
    }
    if pid == 0 {
        unsafe {
            libc::setsid();
            libc::ioctl(slave, libc::TIOCSCTTY, 0);
            libc::dup2(slave, 0);
            libc::dup2(slave, 1);
            libc::dup2(slave, 2);
            if slave > 2 {
                libc::close(slave);
            }
            libc::close(master);
            let mut args: Vec<CString> = argv
                .iter()
                .map(|v| CString::new(v.as_str()).unwrap_or_default())
                .collect();
            let mut ptrs: Vec<*const libc::c_char> = args.iter_mut().map(|v| v.as_ptr()).collect();
            ptrs.push(std::ptr::null());
            libc::execvp(args[0].as_ptr(), ptrs.as_ptr());
            libc::_exit(127);
        }
    }
    unsafe {
        libc::close(slave);
        let flags = libc::fcntl(master, libc::F_GETFL);
        libc::fcntl(master, libc::F_SETFL, flags | libc::O_NONBLOCK);
    }
    Ok(PtySession { pid, master })
}

impl PtySession {
    pub fn resize(&self, cols: u16, rows: u16) -> io::Result<()> {
        let winsize = libc::winsize {
            ws_row: rows,
            ws_col: cols,
            ws_xpixel: 0,
            ws_ypixel: 0,
        };
        let rc = unsafe { libc::ioctl(self.master, libc::TIOCSWINSZ, &winsize) };
        if rc == 0 {
            Ok(())
        } else {
            Err(io::Error::last_os_error())
        }
    }

    pub fn read(&self, max: usize) -> io::Result<String> {
        let mut buf = vec![0u8; max.clamp(1, 64 * 1024)];
        let n = unsafe {
            libc::read(
                self.master,
                buf.as_mut_ptr() as *mut libc::c_void,
                buf.len(),
            )
        };
        if n < 0 {
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::WouldBlock {
                return Ok(String::new());
            }
            return Err(err);
        }
        buf.truncate(n as usize);
        Ok(String::from_utf8_lossy(&buf).into_owned())
    }

    pub fn write(&self, data: &[u8]) -> io::Result<()> {
        let mut rest = data;
        while !rest.is_empty() {
            let n = unsafe {
                libc::write(
                    self.master,
                    rest.as_ptr() as *const libc::c_void,
                    rest.len(),
                )
            };
            if n < 0 {
                return Err(io::Error::last_os_error());
            }
            rest = &rest[n as usize..];
        }
        Ok(())
    }

    pub fn kill(&self, signal: i32) -> io::Result<()> {
        let rc = unsafe { libc::kill(self.pid, signal) };
        if rc == 0 {
            Ok(())
        } else {
            Err(io::Error::last_os_error())
        }
    }
}

pub fn resolve_path(path: &str) -> PathBuf {
    PathBuf::from(path)
}

#[derive(Default)]
pub struct PtyRegistry {
    next: u64,
    sessions: HashMap<u64, Arc<PtySession>>,
}

impl PtyRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn insert(&mut self, session: PtySession) -> u64 {
        self.next += 1;
        self.sessions.insert(self.next, Arc::new(session));
        self.next
    }

    pub fn get(&self, id: u64) -> Option<Arc<PtySession>> {
        self.sessions.get(&id).cloned()
    }

    pub fn remove(&mut self, id: u64) -> bool {
        self.sessions.remove(&id).is_some()
    }
}

pub fn pty_registry() -> Arc<Mutex<PtyRegistry>> {
    Arc::new(Mutex::new(PtyRegistry::new()))
}

#[derive(Debug, Default)]
pub struct SandboxOutput {
    pub status: i32,
    pub stdout: String,
    pub stderr: String,
}

const LL_EXECUTE: u64 = 1 << 0;
const LL_WRITE_FILE: u64 = 1 << 1;
const LL_READ_FILE: u64 = 1 << 2;
const LL_READ_DIR: u64 = 1 << 3;
const LL_REMOVE_DIR: u64 = 1 << 4;
const LL_REMOVE_FILE: u64 = 1 << 5;
const LL_MAKE_CHAR: u64 = 1 << 6;
const LL_MAKE_DIR: u64 = 1 << 7;
const LL_MAKE_REG: u64 = 1 << 8;
const LL_MAKE_SOCK: u64 = 1 << 9;
const LL_MAKE_SYM: u64 = 1 << 10;
const LL_REFER: u64 = 1 << 11;
const LL_TRUNCATE: u64 = 1 << 12;

const READ_ACCESS: u64 = LL_READ_FILE | LL_READ_DIR | LL_EXECUTE;
const WRITE_ACCESS: u64 = LL_WRITE_FILE
    | LL_MAKE_CHAR
    | LL_REMOVE_DIR
    | LL_REMOVE_FILE
    | LL_MAKE_DIR
    | LL_MAKE_REG
    | LL_MAKE_SOCK
    | LL_MAKE_SYM
    | LL_REFER
    | LL_TRUNCATE;

#[repr(C)]
struct RulesetAttr {
    handled_access_fs: u64,
}

#[repr(C, packed)]
struct PathBeneathAttr {
    allowed_access: u64,
    parent_fd: i32,
}

fn sys_landlock_create_ruleset(attr: *const RulesetAttr, size: usize, flags: u32) -> i64 {
    unsafe { libc::syscall(444, attr, size, flags) }
}

fn sys_landlock_add_rule(fd: i32, rule_type: u32, attr: *const PathBeneathAttr, flags: u32) -> i64 {
    unsafe { libc::syscall(445, fd, rule_type, attr, flags) }
}

fn sys_landlock_restrict_self(fd: i32, flags: u32) -> i64 {
    unsafe { libc::syscall(446, fd, flags) }
}

fn landlock_path_rule(ruleset: i32, path: &Path, access: u64) -> io::Result<()> {
    let cpath = std::ffi::CString::new(path.as_os_str().as_bytes())
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
    let fd = unsafe { libc::open(cpath.as_ptr(), libc::O_PATH | libc::O_CLOEXEC) };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    let attr = PathBeneathAttr {
        allowed_access: access,
        parent_fd: fd,
    };
    let rc = sys_landlock_add_rule(ruleset, 1, &attr, 0);
    unsafe { libc::close(fd) };
    if rc != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

fn apply_landlock(writable_root: &Path) -> io::Result<()> {
    let attr = RulesetAttr {
        handled_access_fs: READ_ACCESS | WRITE_ACCESS,
    };
    let ruleset = sys_landlock_create_ruleset(&attr, std::mem::size_of::<RulesetAttr>(), 0);
    if ruleset < 0 {
        return Err(io::Error::last_os_error());
    }
    let ruleset = ruleset as i32;
    let result = (|| {
        landlock_path_rule(ruleset, Path::new("/"), READ_ACCESS)?;
        landlock_path_rule(ruleset, writable_root, READ_ACCESS | WRITE_ACCESS)?;
        let rc = unsafe { libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) };
        if rc != 0 {
            return Err(io::Error::last_os_error());
        }
        let rc = sys_landlock_restrict_self(ruleset, 0);
        if rc != 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    })();
    unsafe { libc::close(ruleset) };
    result
}

#[repr(C)]
struct SockFilter {
    code: u16,
    jt: u8,
    jf: u8,
    k: u32,
}

#[repr(C)]
struct SockFprog {
    len: u16,
    filter: *const SockFilter,
}

fn apply_seccomp_block_network() -> io::Result<()> {
    const BPF_LD_W_ABS: u16 = 0x20;
    const BPF_JMP_JEQ_K: u16 = 0x15;
    const BPF_RET_K: u16 = 0x06;
    const SECCOMP_RET_ALLOW: u32 = 0x7fff_0000;
    const SECCOMP_RET_ERRNO: u32 = 0x0005_0000 | 1; // EPERM
    const SYSCALL_NR_OFFSET: u32 = 0;
    let blocked = [
        libc::SYS_socket,
        libc::SYS_socketpair,
        libc::SYS_connect,
        libc::SYS_bind,
        libc::SYS_listen,
        libc::SYS_accept,
        libc::SYS_accept4,
    ];
    let mut filter: Vec<SockFilter> = Vec::new();
    filter.push(SockFilter {
        code: BPF_LD_W_ABS,
        jt: 0,
        jf: 0,
        k: SYSCALL_NR_OFFSET,
    });
    for nr in blocked {
        filter.push(SockFilter {
            code: BPF_JMP_JEQ_K,
            jt: 0,
            jf: 1,
            k: nr as u32,
        });
        filter.push(SockFilter {
            code: BPF_RET_K,
            jt: 0,
            jf: 0,
            k: SECCOMP_RET_ERRNO,
        });
    }
    filter.push(SockFilter {
        code: BPF_RET_K,
        jt: 0,
        jf: 0,
        k: SECCOMP_RET_ALLOW,
    });
    let prog = SockFprog {
        len: filter.len() as u16,
        filter: filter.as_ptr(),
    };
    let rc = unsafe { libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) };
    if rc != 0 {
        return Err(io::Error::last_os_error());
    }
    let rc = unsafe { libc::prctl(libc::PR_SET_SECCOMP, 2, &prog, 0, 0) };
    if rc != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

pub fn sandbox_run(
    argv: &[String],
    cwd: &Path,
    writable_root: &Path,
) -> Result<SandboxOutput, String> {
    if argv.is_empty() {
        return Err("empty argv".into());
    }
    let writable_root = writable_root.to_path_buf();
    fs::create_dir_all(&writable_root).map_err(|e| e.to_string())?;
    let mut command = Command::new(&argv[0]);
    command
        .args(&argv[1..])
        .current_dir(cwd)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    unsafe {
        use std::os::unix::process::CommandExt;
        command.pre_exec(move || {
            let limit = libc::rlimit {
                rlim_cur: 4096,
                rlim_max: 4096,
            };
            libc::setrlimit(libc::RLIMIT_NPROC, &limit);
            apply_landlock(&writable_root).map_err(|e| {
                eprintln!("sandbox landlock: {e}");
                e
            })?;
            apply_seccomp_block_network().map_err(|e| {
                eprintln!("sandbox seccomp: {e}");
                e
            })?;
            Ok(())
        });
    }
    let output = command.output().map_err(|e| e.to_string())?;
    Ok(SandboxOutput {
        status: output.status.code().unwrap_or(-1),
        stdout: String::from_utf8_lossy(&output.stdout).into_owned(),
        stderr: String::from_utf8_lossy(&output.stderr).into_owned(),
    })
}
