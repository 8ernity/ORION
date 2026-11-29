#[test]
fn test_tauri_config_defines_orion_protocol() {
    let conf_str = include_str!("../tauri.conf.json");
    let conf: serde_json::Value = serde_json::from_str(conf_str).expect("Valid JSON");
    assert_eq!(conf["identifier"], "com.orion.security.desktop");
    let schemes = conf["plugins"]["deep-link"]["schemes"].as_array().expect("schemes list");
    assert!(schemes.iter().any(|s| s == "orion"));
    assert_eq!(conf["bundle"]["windows"]["nsis"]["installerIcon"], "icons/icon.ico");
    assert_eq!(conf["bundle"]["windows"]["nsis"]["uninstallerIcon"], "icons/icon.ico");
}
