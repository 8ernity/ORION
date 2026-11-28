use serde::{Deserialize, Serialize};
use std::path::Path;
use std::process::Command;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const MAX_OUTPUT_BYTES: usize = 64 * 1024;
const SANDBOX_TIMEOUT_SECS: u64 = 60;

fn truncate_output(raw: &[u8]) -> String {
    if raw.len() <= MAX_OUTPUT_BYTES {
        return String::from_utf8_lossy(raw).to_string();
    }
    let mut clipped = String::from_utf8_lossy(&raw[..MAX_OUTPUT_BYTES]).to_string();
    clipped.push_str("\n[OUTPUT TRUNCATED]");
    clipped
}

pub fn build_hardened_docker_args(container_name: &str, snapshot_path: Option<&Path>) -> Vec<String> {
    let mut args = vec![
        "run".to_string(),
        "--rm".to_string(),
        format!("--name={container_name}"),
        "--net=none".to_string(),
        "--pids-limit=64".to_string(),
        "--memory=512m".to_string(),
        "--cpus=1".to_string(),
        "--read-only".to_string(),
        "--cap-drop=ALL".to_string(),
        "--security-opt=no-new-privileges".to_string(),
        "--user=65534:65534".to_string(),
    ];
    if let Some(snap) = snapshot_path {
        args.push("-v".to_string());
        args.push(format!("{}:/workspace:ro", snap.to_string_lossy()));
        args.push("-w".to_string());
        args.push("/workspace".to_string());
    }
    args
}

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

        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let container_name = format!("orion-sandbox-{nonce}");

        let snapshot_buf = if let Some(snapshot) = snapshot_path {
            let snap = Path::new(snapshot);
            if !snap.exists() {
                return Err(format!("SNAPSHOT_NOT_FOUND: Repository snapshot path does not exist: {snapshot}"));
            }
            Some(snap)
        } else {
            None
        };

        let mut docker_cmd = Command::new("docker");
        docker_cmd.args(build_hardened_docker_args(&container_name, snapshot_buf));
        docker_cmd.arg("python:3.11-slim");
        docker_cmd.arg(cmd);
        for a in args {
            docker_cmd.arg(a);
        }
        docker_cmd.stdout(std::process::Stdio::piped());
        docker_cmd.stderr(std::process::Stdio::piped());
        crate::hide_windows_console(&mut docker_cmd);

        let mut tokio_cmd = tokio::process::Command::from(docker_cmd);
        let child = tokio_cmd
            .spawn()
            .map_err(|e| format!("Failed to spawn container execution: {e}"))?;

        let output = match tokio::time::timeout(
            Duration::from_secs(SANDBOX_TIMEOUT_SECS),
            child.wait_with_output(),
        )
        .await
        {
            Ok(Ok(out)) => out,
            Ok(Err(e)) => return Err(format!("Container execution error: {e}")),
            Err(_) => {
                let mut kill_cmd = Command::new("docker");
                kill_cmd.args(["rm", "-f", &container_name]);
                crate::hide_windows_console(&mut kill_cmd);
                let _ = kill_cmd.output();
                return Err(format!("SANDBOX_TIMEOUT: Container execution exceeded {SANDBOX_TIMEOUT_SECS}s and was forcefully terminated."));
            }
        };

        Ok(ExecutionOutput {
            exit_code: output.status.code().unwrap_or(-1),
            stdout: truncate_output(&output.stdout),
            stderr: truncate_output(&output.stderr),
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
