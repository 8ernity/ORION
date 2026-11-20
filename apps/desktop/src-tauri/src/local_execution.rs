use serde::{Deserialize, Serialize};
use std::process::Command;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RuntimeStatus {
    pub docker_available: bool,
    pub git_available: bool,
    pub version: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExecutionOutput {
    pub exit_code: i32,
    pub stdout: String,
    pub stderr: String,
}

pub struct ExecutionEngine {
    mock_unavailable: bool,
}

impl ExecutionEngine {
    pub fn new() -> Self {
        Self { mock_unavailable: false }
    }

    pub fn new_mock_unavailable() -> Self {
        Self { mock_unavailable: true }
    }

    pub async fn check_runtime_status(&self) -> RuntimeStatus {
        if self.mock_unavailable {
            return RuntimeStatus {
                docker_available: false,
                git_available: true,
                version: "0.1.0".to_string(),
                message: "Docker daemon unreachable or stopped. Local sandbox disabled.".to_string(),
            };
        }

        // Probe local docker CLI / daemon
        let docker_check = Command::new("docker")
            .arg("info")
            .output();

        let docker_available = match docker_check {
            Ok(out) => out.status.success(),
            Err(_) => false,
        };

        let git_check = Command::new("git")
            .arg("--version")
            .output();

        let git_available = match git_check {
            Ok(out) => out.status.success(),
            Err(_) => false,
        };

        RuntimeStatus {
            docker_available,
            git_available,
            version: "0.1.0".to_string(),
            message: if docker_available {
                "Local Docker Sandbox available for isolated container execution.".to_string()
            } else {
                "Docker Desktop is required for isolated local sandbox execution and is currently stopped or unavailable.".to_string()
            },
        }
    }

    pub async fn execute_command(&self, cmd: &str, args: &[&str]) -> Result<ExecutionOutput, String> {
        let status = self.check_runtime_status().await;
        if !status.docker_available {
            return Err("LOCAL_SANDBOX_UNAVAILABLE: Docker Desktop is required for isolated local sandbox execution and is currently stopped or unavailable.".to_string());
        }

        // Construct isolated container execution command
        let mut docker_cmd = Command::new("docker");
        docker_cmd.args(&["run", "--rm", "--net=none", "--pids-limit=64", "--memory=512m", "python:3.11-slim"]);
        docker_cmd.arg(cmd);
        for a in args {
            docker_cmd.arg(a);
        }

        let output = docker_cmd.output().map_err(|e| format!("Failed to spawn container execution: {e}"))?;

        Ok(ExecutionOutput {
            exit_code: output.status.code().unwrap_or(-1),
            stdout: String::from_utf8_lossy(&output.stdout).to_string(),
            stderr: String::from_utf8_lossy(&output.stderr).to_string(),
        })
    }
}

#[tauri::command]
pub async fn check_local_runtime_status() -> Result<RuntimeStatus, String> {
    let engine = ExecutionEngine::new();
    Ok(engine.check_runtime_status().await)
}

#[tauri::command]
pub async fn request_container_execution(command: String, args: Vec<String>) -> Result<ExecutionOutput, String> {
    let engine = ExecutionEngine::new();
    let str_args: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
    engine.execute_command(&command, &str_args).await
}
