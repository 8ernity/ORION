pub mod auth;
pub mod backend;
pub mod local_execution;
pub mod repo_snapshot;
pub mod settings;
pub mod tray;

use tauri::{Emitter, Manager, WindowEvent};

/// Suppresses transient Windows terminal windows when spawning CLI tools from a GUI process.
pub(crate) fn hide_windows_console(cmd: &mut std::process::Command) {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(target_os = "windows"))]
    let _ = cmd;
}

pub fn run() {
    let mut builder = tauri::Builder::default();

    // Register single-instance plugin to forward deep-links on Windows
    builder = builder.plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
        if let Some(window) = app.get_webview_window("main") {
            let _ = window.show();
            let _ = window.set_focus();
        }
        // If an orion:// link was passed in argv, dispatch event
        for arg in argv {
            if arg.starts_with("orion://") {
                let _ = app.emit("deep-link-received", arg);
            }
        }
    }));

    // Register deep-link plugin
    builder = builder.plugin(tauri_plugin_deep_link::init());

    // Register shell plugin
    builder = builder.plugin(tauri_plugin_shell::init());

    builder
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.set_decorations(false);
                let start_minimized = std::env::args().any(|arg| arg == "--minimized");
                if start_minimized {
                    let _ = window.minimize();
                } else {
                    let _ = window.maximize();
                }
            }
            #[cfg(any(windows, target_os = "linux"))]
            {
                use tauri_plugin_deep_link::DeepLinkExt;
                let _ = app.deep_link().register("orion");
            }
            tray::setup_tray(app.handle())?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if settings::get_device_settings()
                    .map(|s| s.close_to_tray)
                    .unwrap_or(false)
                {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            backend::get_backend_target,
            backend::set_backend_target,
            backend::update_backend_profile,
            auth::start_browser_oauth,
            auth::handle_deep_link_callback,
            repo_snapshot::prepare_repository_snapshot,
            local_execution::check_local_runtime_status,
            local_execution::request_container_execution,
            settings::get_device_settings,
            settings::save_device_settings,
            settings::get_device_storage_stats,
            settings::cleanup_device_cache,
            tray::update_tray_sessions,
        ])
        .run(tauri::generate_context!())
        .expect("error while running ORION desktop application");
}
