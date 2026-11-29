use serde::{Deserialize, Serialize};
use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager};
use tauri_plugin_shell::ShellExt;

pub const TRAY_ID: &str = "orion-main-tray";
const FEEDBACK_URL: &str = "https://github.com/8ernity/ORION/issues/new";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RecentSessionItem {
    pub id: String,
    pub title: String,
    #[serde(default)]
    pub subtitle: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TrayActionEvent {
    #[serde(rename = "type")]
    pub action_type: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub session_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub path: Option<String>,
}

fn truncate_chars(input: &str, max_chars: usize) -> String {
    let trimmed = input.trim();
    let count = trimmed.chars().count();
    if count <= max_chars {
        return trimmed.to_string();
    }
    let keep: String = trimmed.chars().take(max_chars.saturating_sub(1)).collect();
    format!("{keep}…")
}

fn format_recent_label(item: &RecentSessionItem) -> String {
    let title = if item.title.trim().is_empty() {
        "Untitled conversation".to_string()
    } else {
        truncate_chars(&item.title, 36)
    };
    match item.subtitle.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
        Some(sub) => format!("{title}  ·  {}", truncate_chars(sub, 20)),
        None => title,
    }
}

pub fn restore_and_focus_main_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        if !window.is_maximized().unwrap_or(false) {
            let _ = window.maximize();
        }
        let _ = window.set_focus();
    }
}

pub fn build_tray_menu(
    app: &AppHandle,
    recent: &[RecentSessionItem],
) -> tauri::Result<Menu<tauri::Wry>> {
    let mut builder = MenuBuilder::new(app);

    let recent_header = MenuItemBuilder::with_id("recent-header", "Recent")
        .enabled(false)
        .build(app)?;
    builder = builder.item(&recent_header);

    if recent.is_empty() {
        let empty_item = MenuItemBuilder::with_id("recent-empty", "No recent conversations")
            .enabled(false)
            .build(app)?;
        builder = builder.item(&empty_item);
    } else {
        for item in recent.iter().take(3) {
            let menu_item = MenuItemBuilder::with_id(
                format!("recent:{}", item.id),
                format_recent_label(item),
            )
            .build(app)?;
            builder = builder.item(&menu_item);
        }
    }

    let new_chat = MenuItemBuilder::with_id("new-chat", "New Chat").build(app)?;
    let open_repos = MenuItemBuilder::with_id("nav:/repositories", "Repositories").build(app)?;
    let open_security =
        MenuItemBuilder::with_id("nav:/security", "Security Command Center").build(app)?;
    let open_integrations =
        MenuItemBuilder::with_id("nav:/integrations", "Integrations & Credentials").build(app)?;
    let open_settings =
        MenuItemBuilder::with_id("nav:/settings?section=general", "Settings").build(app)?;
    let send_feedback = MenuItemBuilder::with_id("feedback", "Send Feedback").build(app)?;
    let exit_app = MenuItemBuilder::with_id("exit", "Exit").build(app)?;

    builder
        .separator()
        .item(&new_chat)
        .item(&open_repos)
        .item(&open_security)
        .item(&open_integrations)
        .item(&open_settings)
        .item(&send_feedback)
        .separator()
        .item(&exit_app)
        .build()
}

pub fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let menu = build_tray_menu(app, &[])?;
    let mut tray_builder = TrayIconBuilder::with_id(TRAY_ID)
        .menu(&menu)
        .tooltip("ORION — Autonomous Engineering")
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| {
            let id = event.id().as_ref();
            if let Some(session_id) = id.strip_prefix("recent:") {
                restore_and_focus_main_window(app);
                let _ = app.emit(
                    "tray-action",
                    TrayActionEvent {
                        action_type: "open-session".to_string(),
                        session_id: Some(session_id.to_string()),
                        path: None,
                    },
                );
            } else if id == "new-chat" {
                restore_and_focus_main_window(app);
                let _ = app.emit(
                    "tray-action",
                    TrayActionEvent {
                        action_type: "new-chat".to_string(),
                        session_id: None,
                        path: None,
                    },
                );
            } else if let Some(path) = id.strip_prefix("nav:") {
                restore_and_focus_main_window(app);
                let _ = app.emit(
                    "tray-action",
                    TrayActionEvent {
                        action_type: "navigate".to_string(),
                        session_id: None,
                        path: Some(path.to_string()),
                    },
                );
            } else if id == "feedback" {
                #[allow(deprecated)]
                let _ = app.shell().open(FEEDBACK_URL, None);
            } else if id == "exit" {
                app.exit(0);
            }
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                restore_and_focus_main_window(tray.app_handle());
            }
        });

    if let Some(icon) = app.default_window_icon() {
        tray_builder = tray_builder.icon(icon.clone());
    }

    tray_builder.build(app)?;
    Ok(())
}

#[tauri::command]
pub fn update_tray_sessions(
    app: AppHandle,
    sessions: Vec<RecentSessionItem>,
) -> Result<(), String> {
    if let Some(tray) = app.tray_by_id(TRAY_ID) {
        let menu = build_tray_menu(&app, &sessions).map_err(|e| e.to_string())?;
        tray.set_menu(Some(menu)).map_err(|e| e.to_string())?;
    }
    Ok(())
}
