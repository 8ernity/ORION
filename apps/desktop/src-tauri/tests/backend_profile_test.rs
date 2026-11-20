use orion_desktop::backend::validate_backend_url;

#[test]
fn test_allows_https_and_localhost_only() {
    assert!(validate_backend_url("https://api.orion-security.io").is_ok());
    assert!(validate_backend_url("http://127.0.0.1:8000").is_ok());
    assert!(validate_backend_url("http://localhost:8000").is_ok());
    assert!(validate_backend_url("http://remote-insecure.com").is_err());
}
