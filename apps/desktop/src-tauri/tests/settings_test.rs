use orion_desktop::settings::{cleanup_snapshots_in_dir, DeviceSettings};
use std::fs;
use std::time::{SystemTime, UNIX_EPOCH};

#[test]
fn test_device_settings_defaults_and_honest_capabilities() {
    let defaults = DeviceSettings::default();
    assert_eq!(defaults.preferred_runtime, "docker");
    assert_eq!(defaults.autostart_supported, cfg!(target_os = "windows"));
    assert_eq!(
        defaults.close_to_tray_supported,
        cfg!(any(target_os = "windows", target_os = "macos", target_os = "linux"))
    );
    assert!(defaults.storage_limit_mb >= 256);
}

#[test]
fn test_cleanup_snapshots_only_deletes_inside_snapshots_dir() {
    let unique = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let base = std::env::temp_dir().join(format!("orion_settings_integ_{unique}"));
    let snapshots_dir = base.join("snapshots");
    let unrelated_dir = base.join("keep_me");
    let snap_a = snapshots_dir.join("repo_alpha_123456");

    let _ = fs::remove_dir_all(&base);
    fs::create_dir_all(&snap_a).unwrap();
    fs::create_dir_all(&unrelated_dir).unwrap();
    fs::write(snap_a.join("main.py"), b"print('hi')").unwrap();
    fs::write(unrelated_dir.join("config.json"), b"{}").unwrap();

    let result = cleanup_snapshots_in_dir(&snapshots_dir, None).unwrap();
    assert_eq!(result.removed_snapshots, 1);
    assert_eq!(result.freed_bytes, 11);
    assert!(!snap_a.exists());
    assert!(unrelated_dir.join("config.json").exists());

    let _ = fs::remove_dir_all(&base);
}
