use orion_desktop::local_execution::ExecutionEngine;

#[tokio::test]
async fn test_fails_closed_when_docker_unavailable() {
    let engine = ExecutionEngine::new_mock_unavailable();
    let status = engine.check_runtime_status().await;
    assert_eq!(status.docker_available, false);
    
    let exec_res = engine.execute_command(None, "pytest", &[]).await;
    assert!(exec_res.is_err());
    assert!(exec_res.unwrap_err().contains("LOCAL_SANDBOX_UNAVAILABLE"));
}
