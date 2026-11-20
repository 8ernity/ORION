use std::path::{Component, Path, PathBuf};
use std::fs;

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

#[tauri::command]
pub async fn prepare_repository_snapshot(
    repo_id: String,
    sha: String,
    backend_url: String,
    auth_token: String,
) -> Result<String, String> {
    let target_dir = get_snapshots_dir().join(format!("{}_{}", repo_id.replace('/', "_"), &sha[..sha.len().min(12)]));
    if target_dir.exists() {
        return Ok(target_dir.to_string_lossy().to_string());
    }

    fs::create_dir_all(&target_dir).map_err(|e| e.to_string())?;

    // Download snapshot from authorized backend
    let client = reqwest::Client::new();
    let url = format!("{}/api/v1/repos/{}/snapshot?sha={}", backend_url.trim_end_matches('/'), repo_id, sha);
    let resp = client.get(&url)
        .header("Authorization", format!("Bearer {}", auth_token))
        .send()
        .await
        .map_err(|e| format!("Failed to fetch repository snapshot: {e}"))?;

    if !resp.status().is_success() {
        return Err(format!("Backend returned status {}: unable to retrieve snapshot", resp.status()));
    }

    let bytes = resp.bytes().await.map_err(|e| format!("Failed to read snapshot stream: {e}"))?;
    
    // Write marker manifest
    let manifest_file = target_dir.join(".orion_snapshot.json");
    let manifest = serde_json::json!({
        "repo_id": repo_id,
        "commit_sha": sha,
        "bytes_received": bytes.len(),
        "created_at": chrono_like_now()
    });
    fs::write(&manifest_file, manifest.to_string()).map_err(|e| e.to_string())?;

    Ok(target_dir.to_string_lossy().to_string())
}

fn chrono_like_now() -> String {
    "2026-11-20T23:00:00Z".to_string()
}
