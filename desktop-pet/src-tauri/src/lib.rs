use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};

/// 切换聊天窗口（开/关）
#[tauri::command]
fn toggle_chat(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("chat") {
        // 窗口已存在 → 关闭它
        let _ = window.close();
        return;
    }
    // 不存在 → 创建
    create_chat_window(&app);
}

/// 关闭聊天窗口
#[tauri::command]
fn close_chat(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("chat") {
        let _ = window.close();
    }
}

/// 创建聊天窗口
fn create_chat_window(app: &tauri::AppHandle) {
    let _ = WebviewWindowBuilder::new(
        app,
        "chat",
        WebviewUrl::App("/chat.html".into()),
    )
    .title("8PClaw 智能助手")
    .inner_size(420.0, 680.0)
    .center()
    .decorations(true)
    .resizable(true)
    .minimizable(true)
    .maximizable(true)
    .min_inner_size(320.0, 400.0)
    .build();
}

/// 构建系统托盘
fn setup_tray(app: &tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let show = MenuItem::with_id(app, "show", "显示宠物", true, None::<&str>)?;
    let chat = MenuItem::with_id(app, "chat", "打开聊天", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &chat, &quit])?;

    TrayIconBuilder::new()
        .menu(&menu)
        .tooltip("8PClaw 桌面宠物")
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => {
                if let Some(w) = app.get_webview_window("pet") {
                    let _ = w.show();
                    let _ = w.set_focus();
                }
            }
            "chat" => {
                toggle_chat(app.clone());
            }
            "quit" => {
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                if let Some(w) = tray.app_handle().get_webview_window("pet") {
                    let _ = w.show();
                    let _ = w.set_focus();
                }
            }
        })
        .build(app)?;

    Ok(())
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![toggle_chat, close_chat])
        .setup(|app| {
            setup_tray(app)?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
