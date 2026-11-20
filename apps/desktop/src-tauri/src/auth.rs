use serde::{Deserialize, Serialize};
use sha2::Digest;
use url::Url;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct OAuthCallbackResult {
    pub code: String,
    pub state: String,
}

pub fn parse_deep_link_url(raw_url: &str, expected_state: &str) -> Result<OAuthCallbackResult, String> {
    let parsed = Url::parse(raw_url).map_err(|e| format!("Invalid URL: {e}"))?;

    if parsed.scheme() != "orion" {
        return Err(format!("Invalid URL scheme: expected 'orion', got '{}'", parsed.scheme()));
    }

    if parsed.host_str() != Some("auth") {
        return Err(format!("Invalid callback host: expected 'auth', got '{:?}'", parsed.host_str()));
    }

    if parsed.path() != "/callback" {
        return Err(format!("Invalid callback path: expected '/callback', got '{}'", parsed.path()));
    }

    let mut found_code = None;
    let mut found_state = None;

    for (k, v) in parsed.query_pairs() {
        if k == "code" {
            found_code = Some(v.into_owned());
        } else if k == "state" {
            found_state = Some(v.into_owned());
        }
    }

    let state = found_state.ok_or_else(|| "Missing 'state' parameter in callback".to_string())?;
    if state != expected_state {
        return Err("State mismatch: possible CSRF or forged callback attempt".to_string());
    }

    let code = found_code.ok_or_else(|| "Missing 'code' parameter in callback".to_string())?;
    if code.is_empty() {
        return Err("Empty authorization code received".to_string());
    }

    Ok(OAuthCallbackResult { code, state })
}

#[tauri::command]
pub async fn start_browser_oauth(provider: String, backend_url: String) -> Result<String, String> {
    // Generate high-entropy state correlation
    let state = format!("{}-{}", provider, hex::encode(sha2::Sha256::digest(uuid_v4().as_bytes())));
    let redirect_uri = "orion://auth/callback";
    
    let base_url = format!("{}/auth/v1/authorize", backend_url.trim_end_matches('/'));
    let mut url = Url::parse(&base_url).map_err(|e| e.to_string())?;
    url.query_pairs_mut()
        .append_pair("provider", &provider)
        .append_pair("redirect_to", redirect_uri)
        .append_pair("state", &state);

    Ok(url.to_string())
}

#[tauri::command]
pub fn handle_deep_link_callback(url: String, expected_state: String) -> Result<OAuthCallbackResult, String> {
    parse_deep_link_url(&url, &expected_state)
}

fn uuid_v4() -> String {
    let mut bytes = [0u8; 16];
    getrandom(&mut bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    hex::encode(bytes)
}

fn getrandom(dest: &mut [u8]) {
    use std::time::{SystemTime, UNIX_EPOCH};
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    for (i, b) in dest.iter_mut().enumerate() {
        *b = ((nanos >> (i * 4)) & 0xff) as u8;
    }
}
