//! Newline-delimited JSON-RPC server for spark-exec.

use std::io::{BufRead, BufReader, Write};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::thread;

use serde_json::{json, Value};

use spark_exec::{
    apply_unified_diff, count_tokens, pty_registry, pty_spawn, resolve_path, sandbox_run,
    write_atomic, PtyRegistry,
};

fn response(id: &Value, result: Value) -> Value {
    json!({"id": id, "result": result})
}

fn error(id: &Value, code: i64, message: impl Into<String>) -> Value {
    json!({"id": id, "error": {"code": code, "message": message.into()}})
}

fn handle(req: &Value, ptys: &Arc<Mutex<PtyRegistry>>) -> Value {
    let id = req.get("id").cloned().unwrap_or(Value::Null);
    let method = req.get("method").and_then(Value::as_str).unwrap_or("");
    let params = req.get("params").cloned().unwrap_or_else(|| json!({}));
    let result = match method {
        "ping" => Ok(json!({"ok": true})),
        "fs.write_atomic" => {
            let path = params.get("path").and_then(Value::as_str).unwrap_or("");
            let content = params.get("content").and_then(Value::as_str).unwrap_or("");
            write_atomic(&resolve_path(path), content.as_bytes())
                .map(|_| json!({"path": path, "bytes": content.len()}))
                .map_err(|e| e.to_string())
        }
        "fs.read" => {
            let path = params.get("path").and_then(Value::as_str).unwrap_or("");
            std::fs::read_to_string(path)
                .map(|v| json!({"content": v}))
                .map_err(|e| e.to_string())
        }
        "patch.apply" => {
            let path = params.get("path").and_then(Value::as_str).unwrap_or("");
            let patch = params.get("patch").and_then(Value::as_str).unwrap_or("");
            std::fs::read_to_string(path)
                .map_err(|e| e.to_string())
                .and_then(|original| {
                    apply_unified_diff(&original, patch).map_err(|e| e.to_string())
                })
                .and_then(|next| {
                    write_atomic(&resolve_path(path), next.as_bytes())
                        .map(|_| json!({"path": path, "bytes": next.len()}))
                        .map_err(|e| e.to_string())
                })
        }
        "tokens.count" => {
            let text = params.get("text").and_then(Value::as_str).unwrap_or("");
            match spark_exec::count_tokens_exact(text) {
                Ok(count) => Ok(json!({"count": count, "exact": true})),
                Err(err) => Ok(json!({
                    "count": count_tokens(text),
                    "exact": false,
                    "error": err,
                })),
            }
        }
        "sandbox.run" => {
            let argv: Vec<String> = params
                .get("argv")
                .and_then(Value::as_array)
                .map(|v| {
                    v.iter()
                        .filter_map(Value::as_str)
                        .map(str::to_owned)
                        .collect()
                })
                .unwrap_or_default();
            let cwd = params.get("cwd").and_then(Value::as_str).unwrap_or("/tmp");
            let root = params
                .get("writable_root")
                .and_then(Value::as_str)
                .unwrap_or(cwd);
            sandbox_run(&argv, std::path::Path::new(cwd), std::path::Path::new(root))
                .map(
                    |out| json!({"status": out.status, "stdout": out.stdout, "stderr": out.stderr}),
                )
                .map_err(|e| e)
        }
        "pty.spawn" => {
            let argv: Vec<String> = params
                .get("argv")
                .and_then(Value::as_array)
                .map(|v| {
                    v.iter()
                        .filter_map(Value::as_str)
                        .map(str::to_owned)
                        .collect()
                })
                .unwrap_or_default();
            let cols = params.get("cols").and_then(Value::as_u64).unwrap_or(80) as u16;
            let rows = params.get("rows").and_then(Value::as_u64).unwrap_or(24) as u16;
            pty_spawn(&argv, cols, rows)
                .map(|session| {
                    let pid = session.pid;
                    let id = ptys.lock().unwrap().insert(session);
                    json!({"id": id, "pid": pid})
                })
                .map_err(|e| e.to_string())
        }
        "pty.read" => {
            let id = params.get("id").and_then(Value::as_u64).unwrap_or(0);
            let max = params.get("max").and_then(Value::as_u64).unwrap_or(8192) as usize;
            match ptys.lock().unwrap().get(id) {
                Some(session) => session
                    .read(max)
                    .map(|data| json!({"data": data}))
                    .map_err(|e| e.to_string()),
                None => Err("unknown pty".to_string()),
            }
        }
        "pty.write" => {
            let id = params.get("id").and_then(Value::as_u64).unwrap_or(0);
            let data = params.get("data").and_then(Value::as_str).unwrap_or("");
            match ptys.lock().unwrap().get(id) {
                Some(session) => session
                    .write(data.as_bytes())
                    .map(|_| json!({"ok": true}))
                    .map_err(|e| e.to_string()),
                None => Err("unknown pty".to_string()),
            }
        }
        "pty.resize" => {
            let id = params.get("id").and_then(Value::as_u64).unwrap_or(0);
            let cols = params.get("cols").and_then(Value::as_u64).unwrap_or(80) as u16;
            let rows = params.get("rows").and_then(Value::as_u64).unwrap_or(24) as u16;
            match ptys.lock().unwrap().get(id) {
                Some(session) => session
                    .resize(cols, rows)
                    .map(|_| json!({"ok": true}))
                    .map_err(|e| e.to_string()),
                None => Err("unknown pty".to_string()),
            }
        }
        "pty.kill" => {
            let id = params.get("id").and_then(Value::as_u64).unwrap_or(0);
            let signal = params.get("signal").and_then(Value::as_i64).unwrap_or(15) as i32;
            match ptys.lock().unwrap().get(id) {
                Some(session) => session
                    .kill(signal)
                    .map(|_| json!({"ok": true}))
                    .map_err(|e| e.to_string()),
                None => Err("unknown pty".to_string()),
            }
        }
        "pty.close" => {
            let id = params.get("id").and_then(Value::as_u64).unwrap_or(0);
            ptys.lock().unwrap().remove(id);
            Ok(json!({"ok": true}))
        }
        _ => Err(format!("unknown method: {method}")),
    };
    match result {
        Ok(value) => response(&id, value),
        Err(message) => error(&id, -32000, message),
    }
}

fn serve(mut stream: UnixStream, ptys: Arc<Mutex<PtyRegistry>>) {
    let reader = BufReader::new(match stream.try_clone() {
        Ok(cloned) => cloned,
        Err(_) => return,
    });
    for line in reader.lines() {
        let line = match line {
            Ok(v) if !v.trim().is_empty() => v,
            Ok(_) => continue,
            Err(_) => break,
        };
        let response = match serde_json::from_str::<Value>(&line) {
            Ok(req) => handle(&req, &ptys),
            Err(err) => error(&Value::Null, -32700, format!("parse error: {err}")),
        };
        let mut payload = serde_json::to_vec(&response).unwrap_or_default();
        payload.push(b'\n');
        if stream.write_all(&payload).is_err() {
            break;
        }
    }
}

fn main() -> std::io::Result<()> {
    let socket = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "/run/spark/exec.sock".to_string());
    let path = Path::new(&socket);
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let _ = std::fs::remove_file(path);
    let listener = UnixListener::bind(path)?;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600))?;
    let ptys = pty_registry();
    for stream in listener.incoming() {
        match stream {
            Ok(stream) => {
                let registry = Arc::clone(&ptys);
                thread::spawn(move || serve(stream, registry));
            }
            Err(_) => continue,
        }
    }
    Ok(())
}
