use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct DeviceSettings {
    pub device_id: String,
    pub device_name: String,
    pub launch_on_startup: bool,
    pub start_minimized: bool,
    pub close_to_tray: bool,
    pub preferred_runtime: String,
    pub local_workspace_path: String,
    pub storage_limit_mb: u64,
    pub auto_cleanup_snapshots: bool,
    pub auto_cleanup_days: u32,
    pub autostart_supported: bool,
    pub close_to_tray_supported: bool,
}

impl Default for DeviceSettings {
    fn default() -> Self {
        let host = std::env::var("COMPUTERNAME")
            .or_else(|_| std::env::var("HOSTNAME"))
            .unwrap_or_else(|_| "ORION-Desktop".to_string());
        let data_dir = get_app_data_dir();
        Self {
            device_id: format!("desktop-{}", host.to_lowercase()),
            device_name: host,
            launch_on_startup: false,
            start_minimized: false,
            close_to_tray: false,
            preferred_runtime: "docker".to_string(),
            local_workspace_path: data_dir.join("snapshots").to_string_lossy().to_string(),
            storage_limit_mb: 2048,
            auto_cleanup_snapshots: true,
            auto_cleanup_days: 14,
            autostart_supported: cfg!(target_os = "windows"),
            close_to_tray_supported: cfg!(any(target_os = "windows", target_os = "macos", target_os = "linux")),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DeviceStorageStats {
    pub snapshots_dir: String,
    pub snapshots_bytes: u64,
    pub snapshot_count: usize,
    pub config_dir: String,
    pub temp_bytes: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CleanupResult {
    pub removed_snapshots: usize,
    pub freed_bytes: u64,
}

fn get_app_config_dir() -> PathBuf {
    if let Some(proj_dirs) = directories::ProjectDirs::from("com", "orion", "desktop") {
        let dir = proj_dirs.config_dir().to_path_buf();
        let _ = fs::create_dir_all(&dir);
        dir
    } else {
        PathBuf::from("orion_desktop_config")
    }
}

fn get_app_data_dir() -> PathBuf {
    if let Some(proj_dirs) = directories::ProjectDirs::from("com", "orion", "desktop") {
        let dir = proj_dirs.data_dir().to_path_buf();
        let _ = fs::create_dir_all(&dir);
        dir
    } else {
        PathBuf::from("orion_desktop_data")
    }
}

fn get_device_settings_path() -> PathBuf {
    get_app_config_dir().join("device_settings.json")
}

fn dir_size_and_count(path: &Path) -> (u64, usize) {
    if !path.exists() {
        return (0, 0);
    }
    let mut total_bytes: u64 = 0;
    let mut top_entries: usize = 0;
    if let Ok(entries) = fs::read_dir(path) {
        for entry in entries.flatten() {
            top_entries += 1;
            let p = entry.path();
            if p.is_dir() {
                total_bytes += walk_dir_bytes(&p);
            } else if let Ok(meta) = entry.metadata() {
                total_bytes += meta.len();
            }
        }
    }
    (total_bytes, top_entries)
}

fn walk_dir_bytes(path: &Path) -> u64 {
    let mut total: u64 = 0;
    if let Ok(entries) = fs::read_dir(path) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                total += walk_dir_bytes(&p);
            } else if let Ok(meta) = entry.metadata() {
                total += meta.len();
            }
        }
    }
    total
}

#[cfg(target_os = "windows")]
fn apply_windows_autostart(enabled: bool, minimized: bool) -> Result<(), String> {
    use std::process::Command;
    let run_key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";
    if enabled {
        let exe_path = std::env::current_exe().map_err(|e| format!("Failed to locate executable: {e}"))?;
        let val = if minimized {
            format!("\"{}\" --minimized", exe_path.to_string_lossy())
        } else {
            format!("\"{}\"", exe_path.to_string_lossy())
        };
        let mut add_cmd = Command::new("reg");
        add_cmd.args(["add", run_key, "/v", "ORIONDesktop", "/t", "REG_SZ", "/d", &val, "/f"]);
        crate::hide_windows_console(&mut add_cmd);
        let out = add_cmd
            .output()
            .map_err(|e| format!("Failed to update Windows startup registry: {e}"))?;
        if !out.status.success() {
            return Err(format!("Registry update failed: {}", String::from_utf8_lossy(&out.stderr)));
        }
    } else {
        let mut del_cmd = Command::new("reg");
        del_cmd.args(["delete", run_key, "/v", "ORIONDesktop", "/f"]);
        crate::hide_windows_console(&mut del_cmd);
        let _ = del_cmd.output();
    }
    Ok(())
}

#[cfg(not(target_os = "windows"))]
fn apply_windows_autostart(_enabled: bool, _minimized: bool) -> Result<(), String> {
    Ok(())
}

#[tauri::command]
pub fn get_device_settings() -> Result<DeviceSettings, String> {
    let path = get_device_settings_path();
    let mut settings = if path.exists() {
        let raw = fs::read_to_string(&path).map_err(|e| e.to_string())?;
        serde_json::from_str::<DeviceSettings>(&raw).unwrap_or_default()
    } else {
        DeviceSettings::default()
    };
    settings.autostart_supported = cfg!(target_os = "windows");
    settings.close_to_tray_supported = cfg!(any(target_os = "windows", target_os = "macos", target_os = "linux"));
    Ok(settings)
}

#[tauri::command]
pub fn save_device_settings(mut settings: DeviceSettings) -> Result<DeviceSettings, String> {
    if settings.preferred_runtime != "docker" && settings.preferred_runtime != "local_isolated" {
        return Err("Invalid preferred_runtime; expected 'docker' or 'local_isolated'.".to_string());
    }
    if settings.storage_limit_mb < 256 || settings.storage_limit_mb > 102400 {
        return Err("storage_limit_mb must be between 256 MB and 102400 MB.".to_string());
    }
    settings.autostart_supported = cfg!(target_os = "windows");
    settings.close_to_tray_supported = cfg!(any(target_os = "windows", target_os = "macos", target_os = "linux"));
    if !settings.close_to_tray_supported {
        settings.close_to_tray = false;
    }

    if settings.autostart_supported {
        apply_windows_autostart(settings.launch_on_startup, settings.start_minimized)?;
    } else if settings.launch_on_startup {
        return Err("Launch on startup is only supported on Windows desktop builds.".to_string());
    }

    let path = get_device_settings_path();
    let serialized = serde_json::to_string_pretty(&settings).map_err(|e| e.to_string())?;
    fs::write(&path, serialized).map_err(|e| e.to_string())?;
    Ok(settings)
}

#[tauri::command]
pub fn get_device_storage_stats() -> Result<DeviceStorageStats, String> {
    let data_dir = get_app_data_dir();
    let snapshots_dir = data_dir.join("snapshots");
    let temp_dir = data_dir.join("temp");
    let (snapshots_bytes, snapshot_count) = dir_size_and_count(&snapshots_dir);
    let (temp_bytes, _) = dir_size_and_count(&temp_dir);
    Ok(DeviceStorageStats {
        snapshots_dir: snapshots_dir.to_string_lossy().to_string(),
        snapshots_bytes,
        snapshot_count,
        config_dir: get_app_config_dir().to_string_lossy().to_string(),
        temp_bytes,
    })
}

pub fn cleanup_snapshots_in_dir(snapshots_dir: &Path, older_than_days: Option<u32>) -> Result<CleanupResult, String> {
    if !snapshots_dir.exists() {
        return Ok(CleanupResult {
            removed_snapshots: 0,
            freed_bytes: 0,
        });
    }
    let now_secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_secs();
    let cutoff_secs = older_than_days.map(|d| u64::from(d) * 86_400);

    let mut removed = 0usize;
    let mut freed = 0u64;
    let entries = fs::read_dir(snapshots_dir).map_err(|e| e.to_string())?;
    for entry in entries.flatten() {
        let p = entry.path();
        if !p.is_dir() {
            continue;
        }
        // Only remove ORION-managed snapshot directories inside snapshots_dir
        let should_remove = match cutoff_secs {
            Some(max_age) => {
                if let Ok(meta) = entry.metadata() {
                    if let Ok(modified) = meta.modified() {
                        let age = now_secs.saturating_sub(
                            modified.duration_since(UNIX_EPOCH).unwrap_or_default().as_secs(),
                        );
                        age >= max_age
                    } else {
                        false
                    }
                } else {
                    false
                }
            }
            None => true,
        };
        if should_remove {
            let size = walk_dir_bytes(&p);
            fs::remove_dir_all(&p).map_err(|e| format!("Failed to remove snapshot cache {:?}: {e}", p))?;
            removed += 1;
            freed += size;
        }
    }
    Ok(CleanupResult {
        removed_snapshots: removed,
        freed_bytes: freed,
    })
}

#[tauri::command]
pub fn cleanup_device_cache(older_than_days: Option<u32>) -> Result<CleanupResult, String> {
    let snapshots_dir = get_app_data_dir().join("snapshots");
    cleanup_snapshots_in_dir(&snapshots_dir, older_than_days)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_cleanup_only_removes_inside_target_dir() {
        let base = std::env::temp_dir().join("orion_test_snapshot_cleanup");
        let _ = fs::remove_dir_all(&base);
        let snap1 = base.join("owner_repo_deadbeef");
        fs::create_dir_all(&snap1).unwrap();
        fs::write(snap1.join("file.txt"), b"hello world").unwrap();

        let res = cleanup_snapshots_in_dir(&base, None).unwrap();
        assert_eq!(res.removed_snapshots, 1);
        assert_eq!(res.freed_bytes, 11);
        assert!(!snap1.exists());
        let _ = fs::remove_dir_all(&base);
    }
}
