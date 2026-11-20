use orion_desktop::repo_snapshot::validate_archive_entry_path;
use std::path::Path;

#[test]
fn test_rejects_zip_slip_and_relative_escapes() {
    let dest_dir = Path::new("C:\\Users\\user\\AppData\\Local\\Orion\\workspaces\\w1");
    assert!(validate_archive_entry_path(dest_dir, "src/main.rs").is_ok());
    assert!(validate_archive_entry_path(dest_dir, "../outside.txt").is_err());
    assert!(validate_archive_entry_path(dest_dir, "C:\\Windows\\System32\\bad.dll").is_err());
    assert!(validate_archive_entry_path(dest_dir, "..\\..\\evil.sh").is_err());
}
