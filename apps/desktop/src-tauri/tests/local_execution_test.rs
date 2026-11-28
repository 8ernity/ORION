use orion_desktop::local_execution::{build_hardened_docker_args, ExecutionEngine};
use std::path::Path;

#[tokio::test]
async fn test_fails_closed_when_docker_unavailable() {
    let engine = ExecutionEngine::new_mock_unavailable();
    let status = engine.check_runtime_status().await;
    assert_eq!(status.docker_available, false);
    
    let exec_res = engine.execute_command(None, "pytest", &[]).await;
    assert!(exec_res.is_err());
    assert!(exec_res.unwrap_err().contains("LOCAL_SANDBOX_UNAVAILABLE"));
}

#[test]
fn test_hardened_docker_flags_enforced() {
    let args = build_hardened_docker_args("orion-test", Some(Path::new("/tmp/snap")));
    assert!(args.contains(&"--net=none".to_string()));
    assert!(args.contains(&"--cap-drop=ALL".to_string()));
    assert!(args.contains(&"--security-opt=no-new-privileges".to_string()));
    assert!(args.contains(&"--read-only".to_string()));
    assert!(args.contains(&"--user=65534:65534".to_string()));
    assert!(args.contains(&"--cpus=1".to_string()));
    assert!(args.iter().any(|a| a.ends_with(":/workspace:ro")));
}
