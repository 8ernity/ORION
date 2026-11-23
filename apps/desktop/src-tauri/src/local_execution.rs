use serde::{Deserialize, Serialize};
use std::path::Path;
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

        // Probe local docker CLI / daemon with quick check
        let mut docker_probe = Command::new("docker");
        docker_probe.arg("info");
        crate::hide_windows_console(&mut docker_probe);
        let docker_check = docker_probe.output();

        let docker_available = match docker_check {
            Ok(out) => out.status.success(),
            Err(_) => false,
        };

        let mut git_probe = Command::new("git");
        git_probe.arg("--version");
        crate::hide_windows_console(&mut git_probe);
        let git_check = git_probe.output();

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

    pub async fn execute_command(
        &self,
        snapshot_path: Option<&str>,
        cmd: &str,
        args: &[&str],
    ) -> Result<ExecutionOutput, String> {
        let status = self.check_runtime_status().await;
        if !status.docker_available {
            return Err("LOCAL_SANDBOX_UNAVAILABLE: Docker Desktop is required for isolated local sandbox execution and is currently stopped or unavailable. Select hosted execution or start Docker Desktop.".to_string());
        }

        // Construct hardened, isolated container execution command
        let mut docker_cmd = Command::new("docker");
        docker_cmd.args(&[
            "run",
            "--rm",
            "--net=none",
            "--pids-limit=64",
            "--memory=512m",
            "--read-only",
        ]);

        if let Some(snapshot) = snapshot_path {
            let snap = Path::new(snapshot);
            if !snap.exists() {
                return Err(format!("SNAPSHOT_NOT_FOUND: Repository snapshot path does not exist: {snapshot}"));
            }
            docker_cmd.args(&[
                "-v",
                &format!("{}:/workspace:ro", snap.to_string_lossy()),
                "-w",
                "/workspace",
            ]);
        }

        docker_cmd.arg("python:3.11-slim");
        docker_cmd.arg(cmd);
        for a in args {
            docker_cmd.arg(a);
        }
        crate::hide_windows_console(&mut docker_cmd);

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
pub async fn request_container_execution(
    snapshot_path: Option<String>,
    command: String,
    args: Vec<String>,
) -> Result<ExecutionOutput, String> {
    let engine = ExecutionEngine::new();
    let str_args: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
    engine.execute_command(snapshot_path.as_deref(), &command, &str_args).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn test_mock_unavailable_runtime() {
        let engine = ExecutionEngine::new_mock_unavailable();
        let status = engine.check_runtime_status().await;
        assert!(!status.docker_available);
        let res = engine.execute_command(None, "echo", &["test"]).await;
        assert!(res.is_err());
        assert!(res.unwrap_err().contains("LOCAL_SANDBOX_UNAVAILABLE"));
    }
}
