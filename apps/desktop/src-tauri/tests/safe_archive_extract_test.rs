use orion_desktop::repo_snapshot::{extract_tar_gz, validate_archive_entry_path};
use flate2::write::GzEncoder;
use flate2::Compression;
use std::path::Path;
use tar::{Builder, EntryType, Header};

#[test]
fn test_rejects_zip_slip_and_relative_escapes() {
    let dest_dir = Path::new("C:\\Users\\user\\AppData\\Local\\Orion\\workspaces\\w1");
    assert!(validate_archive_entry_path(dest_dir, "src/main.rs").is_ok());
    assert!(validate_archive_entry_path(dest_dir, "../outside.txt").is_err());
    assert!(validate_archive_entry_path(dest_dir, "C:\\Windows\\System32\\bad.dll").is_err());
    assert!(validate_archive_entry_path(dest_dir, "..\\..\\evil.sh").is_err());
}

#[test]
fn test_extract_skips_symlinks_and_rejects_corrupt_archive() {
    let tmp = std::env::temp_dir().join("orion_rust_snap_test");
    let _ = std::fs::remove_dir_all(&tmp);
    std::fs::create_dir_all(&tmp).unwrap();

    // 1. Corrupt archive fails cleanly
    assert!(extract_tar_gz(&tmp, b"not-a-valid-gzip").is_err());

    // 2. Archive containing valid file + symlink skips symlink safely
    let mut tar_gz = Vec::new();
    {
        let enc = GzEncoder::new(&mut tar_gz, Compression::default());
        let mut builder = Builder::new(enc);

        let data = b"print('ok')\n";
        let mut hdr = Header::new_gnu();
        hdr.set_size(data.len() as u64);
        hdr.set_mode(0o644);
        hdr.set_cksum();
        builder
            .append_data(&mut hdr, "owner-repo-abc123/src/app.py", &data[..])
            .unwrap();

        let mut sym = Header::new_gnu();
        sym.set_entry_type(EntryType::Symlink);
        sym.set_size(0);
        sym.set_cksum();
        builder
            .append_link(&mut sym, "owner-repo-abc123/evil_link", "/etc/passwd")
            .unwrap();

        builder.into_inner().unwrap().finish().unwrap();
    }

    let extracted = extract_tar_gz(&tmp, &tar_gz).unwrap();
    assert_eq!(extracted, 1);
    assert!(tmp.join("src").join("app.py").is_file());
    assert!(!tmp.join("evil_link").exists());
    let _ = std::fs::remove_dir_all(&tmp);
}
