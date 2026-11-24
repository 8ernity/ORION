use serde::{Deserialize, Serialize};
use sha2::Digest;
use std::fs;
use std::path::PathBuf;
use url::Url;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BackendProfile {
    pub id: String,
    pub name: String,
    pub url: String,
    pub is_local: bool,
    #[serde(default = "default_environment")]
    pub environment: String,
    #[serde(default)]
    pub user_id: Option<String>,
    #[serde(default)]
    pub workspace_id: Option<String>,
    #[serde(default)]
    pub instance_id: Option<String>,
}

fn default_environment() -> String {
    "development".to_string()
}

impl Default for BackendProfile {
    fn default() -> Self {
        Self {
            id: "local-dev".to_string(),
            name: "Local Development".to_string(),
            url: "http://127.0.0.1:8000".to_string(),
            is_local: true,
            environment: "development".to_string(),
            user_id: None,
            workspace_id: None,
            instance_id: Some("orion-api-local-8000".to_string()),
        }
    }
}

pub fn validate_backend_url(url_str: &str) -> Result<String, String> {
    let parsed = Url::parse(url_str).map_err(|e| format!("Invalid URL: {e}"))?;

    let host_str = parsed.host_str().unwrap_or("");
    let is_loopback = host_str == "127.0.0.1" || host_str == "localhost" || host_str == "::1";

    match parsed.scheme() {
        "https" => Ok(url_str.trim_end_matches('/').to_string()),
        "http" if is_loopback => Ok(url_str.trim_end_matches('/').to_string()),
        "http" => Err("Insecure HTTP connections are only allowed for loopback addresses (127.0.0.1 / localhost). Hosted connections must use HTTPS.".to_string()),
        other => Err(format!("Unsupported URL scheme: {other}")),
    }
}

fn get_config_path() -> PathBuf {
    if let Some(proj_dirs) = directories::ProjectDirs::from("com", "orion", "desktop") {
        let dir = proj_dirs.config_dir();
        let _ = fs::create_dir_all(dir);
        dir.join("backend_profile.json")
    } else {
        PathBuf::from("backend_profile.json")
    }
}

#[tauri::command]
pub fn get_backend_target() -> Result<BackendProfile, String> {
    let path = get_config_path();
    if path.exists() {
        let content = fs::read_to_string(&path).map_err(|e| e.to_string())?;
        let profile: BackendProfile = serde_json::from_str(&content).map_err(|e| e.to_string())?;
        Ok(profile)
    } else {
        Ok(BackendProfile::default())
    }
}

#[tauri::command]
pub fn set_backend_target(url: String) -> Result<BackendProfile, String> {
    let clean_url = validate_backend_url(&url)?;
    let parsed = Url::parse(&clean_url).map_err(|e| e.to_string())?;
    let host_str = parsed.host_str().unwrap_or("");
    let is_local = host_str == "127.0.0.1" || host_str == "localhost";

    let profile = BackendProfile {
        id: if is_local { "local-dev".into() } else { "custom-hosted".into() },
        name: if is_local { "Local Server".into() } else { host_str.into() },
        url: clean_url.clone(),
        is_local,
        environment: if is_local { "development".into() } else { "production".into() },
        user_id: None,
        workspace_id: None,
        instance_id: Some(format!("inst-{}", &hex::encode(sha2::Sha256::digest(clean_url.as_bytes()))[..8])),
    };

    let path = get_config_path();
    let json = serde_json::to_string_pretty(&profile).map_err(|e| e.to_string())?;
    fs::write(&path, json).map_err(|e| e.to_string())?;

    Ok(profile)
}

#[tauri::command]
pub fn update_backend_profile(
    user_id: Option<String>,
    workspace_id: Option<String>,
    environment: Option<String>,
) -> Result<BackendProfile, String> {
    let mut profile = get_backend_target()?;
    if let Some(uid) = user_id {
        profile.user_id = Some(uid);
    }
    if let Some(ws) = workspace_id {
        profile.workspace_id = Some(ws);
    }
    if let Some(env) = environment {
        profile.environment = env;
    }
    let path = get_config_path();
    let json = serde_json::to_string_pretty(&profile).map_err(|e| e.to_string())?;
    fs::write(&path, json).map_err(|e| e.to_string())?;
    Ok(profile)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_allows_https_and_localhost_only() {
        assert!(validate_backend_url("https://api.orion-security.io").is_ok());
        assert!(validate_backend_url("http://127.0.0.1:8000").is_ok());
        assert!(validate_backend_url("http://localhost:8000").is_ok());
        assert!(validate_backend_url("http://remote-insecure.com").is_err());
    }
}
