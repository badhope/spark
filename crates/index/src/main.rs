//! CLI: spark-index <repo> [--max-files N] [--max-bytes N]
use std::path::Path;

use spark_index::{index_repo, index_repo_cached, Options};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let root = args.next().ok_or("usage: spark-index <repo>")?;
    let mut options = Options::default();
    let mut cache: Option<std::path::PathBuf> = None;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--max-files" => {
                options.max_files = args.next().ok_or("missing value")?.parse()?;
            }
            "--max-bytes" => {
                options.max_bytes = args.next().ok_or("missing value")?.parse()?;
            }
            "--cache" => {
                cache = Some(args.next().ok_or("missing value")?.into());
            }
            other => return Err(format!("unknown arg: {other}").into()),
        }
    }
    let index = match cache {
        Some(path) => index_repo_cached(Path::new(&root), options, &path)?,
        None => index_repo(Path::new(&root), options)?,
    };
    println!("{}", serde_json::to_string_pretty(&index)?);
    Ok(())
}
