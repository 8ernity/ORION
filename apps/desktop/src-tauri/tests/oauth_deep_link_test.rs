use orion_desktop::auth::parse_deep_link_url;

#[test]
fn test_parses_valid_callback_and_extracts_code() {
    let url = "orion://auth/callback?code=test-auth-code&state=expected-state-123";
    let res = parse_deep_link_url(url, "expected-state-123").expect("Valid callback");
    assert_eq!(res.code, "test-auth-code");
}

#[test]
fn test_rejects_state_mismatch_forged_callback() {
    let url = "orion://auth/callback?code=attacker-code&state=wrong-state";
    let res = parse_deep_link_url(url, "expected-state-123");
    assert!(res.is_err());
}

#[test]
fn test_rejects_non_orion_schemes() {
    let url = "https://evil.com/auth/callback?code=evil&state=expected-state-123";
    let res = parse_deep_link_url(url, "expected-state-123");
    assert!(res.is_err());
}
