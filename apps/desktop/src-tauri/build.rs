fn main() {
    tauri_build::try_build(tauri_build::Attributes::new()).expect("failed to run tauri-build");
    if let Ok(out_dir) = std::env::var("OUT_DIR") {
        let res_path = std::path::Path::new(&out_dir).join("libresource.a");
        if res_path.is_file() {
            println!("cargo:rustc-link-arg-tests={}", res_path.display());
        }
    }
}
