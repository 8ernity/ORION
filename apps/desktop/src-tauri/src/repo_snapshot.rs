use std::path::{Component, Path, PathBuf};
use std::fs::{self, File};
use std::io::{Cursor, Read, Write};
use std::time::{SystemTime, UNIX_EPOCH};
use flate2::read::GzDecoder;
use tar::Archive;

const MAX_ARCHIVE_BYTES: u64 = 150 * 1024 * 1024;
const MAX_EXTRACTED_FILES: usize = 20_000;
const MAX_EXTRACTED_BYTES: u64 = 512 * 1024 * 1024;

pub fn validate_archive_entry_path(dest_dir: &Path, entry_path: &str) -> Result<PathBuf, String> {
    let path = Path::new(entry_path);

    // Check for root or prefix components (e.g., C:\, /etc, \\server)
    for comp in path.components() {
        match comp {
            Component::Prefix(_) | Component::RootDir => {
                return Err(format!("Absolute or prefixed paths are forbidden in snapshots: '{entry_path}'"));
            }
            Component::ParentDir => {
                return Err(format!("Path traversal ('..') is strictly forbidden: '{entry_path}'"));
            }
            Component::Normal(_) | Component::CurDir => {}
        }
    }

    let joined = dest_dir.join(path);
    // Ensure clean relative binding without normalization escape
    let normalized = normalize_path(&joined);
    if !normalized.starts_with(dest_dir) {
        return Err(format!("Entry path resolves outside destination workspace: '{entry_path}'"));
    }

    Ok(normalized)
}

fn normalize_path(path: &Path) -> PathBuf {
    let mut components = Vec::new();
    for comp in path.components() {
        match comp {
            Component::Prefix(p) => components.push(Component::Prefix(p)),
            Component::RootDir => components.push(Component::RootDir),
            Component::CurDir => {}
            Component::ParentDir => {
                if let Some(last) = components.last() {
                    if matches!(last, Component::Normal(_)) {
                        components.pop();
                        continue;
                    }
                }
                components.push(Component::ParentDir);
            }
            Component::Normal(c) => components.push(Component::Normal(c)),
        }
    }
    components.into_iter().collect()
}

fn get_snapshots_dir() -> PathBuf {
    if let Some(proj_dirs) = directories::ProjectDirs::from("com", "orion", "desktop") {
        let dir = proj_dirs.data_dir().join("snapshots");
        let _ = fs::create_dir_all(&dir);
        dir
    } else {
        PathBuf::from("snapshots")
    }
}

pub fn extract_tar_gz_reader<R: Read>(dest_dir: &Path, reader: R) -> Result<usize, String> {
    let decoder = GzDecoder::new(reader);
    let mut archive = Archive::new(decoder);

    let mut extracted_count: usize = 0;
    let mut extracted_bytes: u64 = 0;
    let entries = archive.entries().map_err(|e| format!("Failed to read tar archive entries: {e}"))?;

    for entry_res in entries {
        let mut entry = entry_res.map_err(|e| format!("Corrupt archive entry: {e}"))?;
        let entry_type = entry.header().entry_type();

        // Reject symlinks, hardlinks, devices, fifos (fail-closed security)
        if entry_type.is_symlink() || entry_type.is_hard_link() || !entry_type.is_dir() && !entry_type.is_file() {
            continue;
        }

        let raw_path = entry.path().map_err(|e| format!("Invalid tar entry path: {e}"))?;
        // Tarball from GitHub wraps everything in `<owner>-<repo>-<sha>/` prefix
        let components: Vec<_> = raw_path.components().collect();
        let relative_path: PathBuf = if components.len() > 1 {
            components[1..].iter().collect()
        } else {
            continue;
        };

        let safe_dest = validate_archive_entry_path(dest_dir, &relative_path.to_string_lossy())?;

        if entry_type.is_dir() {
            fs::create_dir_all(&safe_dest).map_err(|e| format!("Failed to create dir {:?}: {e}", safe_dest))?;
        } else if entry_type.is_file() {
            extracted_count += 1;
            if extracted_count > MAX_EXTRACTED_FILES {
                return Err(format!("Snapshot archive exceeds maximum allowed file count ({MAX_EXTRACTED_FILES})"));
            }
            let entry_size = entry.header().size().map_err(|e| format!("Invalid tar entry size: {e}"))?;
            extracted_bytes = extracted_bytes.saturating_add(entry_size);
            if extracted_bytes > MAX_EXTRACTED_BYTES {
                return Err(format!("Snapshot archive exceeds maximum extracted size ({MAX_EXTRACTED_BYTES} bytes)"));
            }
            if let Some(parent) = safe_dest.parent() {
                fs::create_dir_all(parent).map_err(|e| format!("Failed to create parent dir {:?}: {e}", parent))?;
            }
            entry.unpack(&safe_dest).map_err(|e| format!("Failed to unpack file {:?}: {e}", safe_dest))?;
        }
    }

    Ok(extracted_count)
}

pub fn extract_tar_gz(dest_dir: &Path, archive_bytes: &[u8]) -> Result<usize, String> {
    if archive_bytes.len() as u64 > MAX_ARCHIVE_BYTES {
        return Err(format!("Snapshot archive exceeds maximum size ({MAX_ARCHIVE_BYTES} bytes)"));
    }
    extract_tar_gz_reader(dest_dir, Cursor::new(archive_bytes))
}

fn validate_safe_identifier(value: &str, label: &str) -> Result<(), String> {
    if value.is_empty()
        || value.len() > 128
        || value.contains("..")
        || !value.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.')
    {
        return Err(format!("INVALID_{}: malformed snapshot parameter", label.to_uppercase()));
    }
    Ok(())
}

#[tauri::command]
pub async fn prepare_repository_snapshot(
    repo_id: String,
    sha: String,
    backend_url: String,
    auth_token: String,
) -> Result<String, String> {
    validate_safe_identifier(&repo_id, "repo_id")?;
    validate_safe_identifier(&sha, "sha")?;

    let short_sha = &sha[..sha.len().min(12)];
    let target_dir = get_snapshots_dir().join(format!("{}_{}", repo_id.replace('/', "_"), short_sha));
    if target_dir.exists() && target_dir.join(".orion_snapshot.json").exists() {
        return Ok(target_dir.to_string_lossy().to_string());
    }

    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let stage_dir = get_snapshots_dir().join(format!(".staging_{}_{}_{}", repo_id.replace('/', "_"), short_sha, nonce));
    let archive_path = get_snapshots_dir().join(format!(".archive_{}_{}_{}.tar.gz", repo_id.replace('/', "_"), short_sha, nonce));

    let result: Result<(), String> = async {
        fs::create_dir_all(&stage_dir).map_err(|e| e.to_string())?;

        // Download snapshot from authorized backend via chunked streaming (no unbounded RAM buffering)
        let client = reqwest::Client::new();
        let url = format!("{}/api/v1/repos/{}/snapshot?sha={}", backend_url.trim_end_matches('/'), repo_id, sha);
        let mut resp = client.get(&url)
            .header("Authorization", format!("Bearer {}", auth_token))
            .send()
            .await
            .map_err(|e| format!("Failed to fetch repository snapshot: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("Backend returned status {}: unable to retrieve snapshot", resp.status()));
        }

        if let Some(header_sha) = resp.headers().get("x-commit-sha").and_then(|v| v.to_str().ok()) {
            if !sha.is_empty() && !header_sha.eq_ignore_ascii_case(&sha) && !header_sha.starts_with(&sha) {
                return Err(format!("SNAPSHOT_SHA_MISMATCH: expected commit {sha}, got {header_sha}"));
            }
        }

        if let Some(cl) = resp.content_length() {
            if cl > MAX_ARCHIVE_BYTES {
                return Err(format!("Snapshot archive exceeds maximum size ({MAX_ARCHIVE_BYTES} bytes)"));
            }
        }

        let mut total_bytes: u64 = 0;
        {
            let mut archive_file = File::create(&archive_path).map_err(|e| format!("Failed to create snapshot temp file: {e}"))?;
            while let Some(chunk) = resp.chunk().await.map_err(|e| format!("Failed to read snapshot stream: {e}"))? {
                total_bytes = total_bytes.saturating_add(chunk.len() as u64);
                if total_bytes > MAX_ARCHIVE_BYTES {
                    return Err(format!("Snapshot stream exceeds maximum size ({MAX_ARCHIVE_BYTES} bytes)"));
                }
                archive_file.write_all(&chunk).map_err(|e| format!("Failed to write snapshot temp file: {e}"))?;
            }
            archive_file.flush().map_err(|e| e.to_string())?;
        }

        let read_file = File::open(&archive_path).map_err(|e| format!("Failed to open downloaded archive: {e}"))?;
        let files_extracted = extract_tar_gz_reader(&stage_dir, read_file)?;

        let manifest_file = stage_dir.join(".orion_snapshot.json");
        let manifest = serde_json::json!({
            "repo_id": repo_id,
            "commit_sha": sha,
            "bytes_received": total_bytes,
            "files_extracted": files_extracted,
            "created_at": utc_timestamp_now()
        });
        fs::write(&manifest_file, manifest.to_string()).map_err(|e| e.to_string())?;

        if target_dir.exists() {
            let _ = fs::remove_dir_all(&target_dir);
        }
        fs::rename(&stage_dir, &target_dir).map_err(|e| format!("Failed to finalize snapshot directory: {e}"))?;
        Ok(())
    }.await;

    let _ = fs::remove_file(&archive_path);
    if result.is_err() {
        let _ = fs::remove_dir_all(&stage_dir);
    }
    result?;

    Ok(target_dir.to_string_lossy().to_string())
}

fn utc_timestamp_now() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("unix:{secs}")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_validate_path_safe() {
        let base = PathBuf::from("snapshots").join("owner_repo_12345");
        let safe = validate_archive_entry_path(&base, "src/main.rs").unwrap();
        assert!(safe.starts_with(&base));
    }

    #[test]
    fn test_validate_path_traversal_rejected() {
        let base = PathBuf::from("snapshots").join("owner_repo_12345");
        let res = validate_archive_entry_path(&base, "../evil.txt");
        assert!(res.is_err());
    }

    #[test]
    fn test_validate_absolute_path_rejected() {
        let base = PathBuf::from("snapshots").join("owner_repo_12345");
        let res = validate_archive_entry_path(&base, "/etc/passwd");
        assert!(res.is_err());
    }
}
