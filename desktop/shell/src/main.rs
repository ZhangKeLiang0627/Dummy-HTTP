#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
#![allow(non_snake_case, non_upper_case_globals)]

use std::env;
use std::fs;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicI32, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;

const kTitle: &str = "Dummy Robot 上位机";
const kHost: &str = "127.0.0.1";
const kReadyTimeout: Duration = Duration::from_secs(30);

#[cfg(target_os = "linux")]
const kSidecarName: &str = "dummy-panel-server";
#[cfg(target_os = "linux")]
const kSidecarBytes: &[u8] = include_bytes!("../binaries/dummy-panel-server-linux-x86_64");

#[cfg(target_os = "windows")]
const kSidecarName: &str = "dummy-panel-server.exe";
#[cfg(target_os = "windows")]
const kSidecarBytes: &[u8] = include_bytes!("../binaries/dummy-panel-server-windows-x64.exe");

static kSidecarPid: AtomicI32 = AtomicI32::new(0);

#[cfg(unix)]
extern "C" fn handleSignal(_signal: i32) {
    let pid = kSidecarPid.load(Ordering::SeqCst);
    if pid > 0 {
        unsafe {
            libc::kill(pid, libc::SIGTERM);
        }
    }
    unsafe {
        libc::_exit(0);
    }
}

#[cfg(unix)]
fn installSignalHandlers() {
    unsafe {
        libc::signal(libc::SIGTERM, handleSignal as usize);
        libc::signal(libc::SIGINT, handleSignal as usize);
    }
}

fn digest(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf29ce484222325;
    for byte in bytes {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

fn dataDir() -> PathBuf {
    #[cfg(target_os = "windows")]
    let base = env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(env::var_os("USERPROFILE").unwrap_or_default()));
    #[cfg(not(target_os = "windows"))]
    let base = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or_else(|| PathBuf::from(env::var_os("HOME").unwrap_or_default()).join(".local/share"));
    base.join("dummy-panel")
}

fn runtimeBinary() -> Result<PathBuf, String> {
    let dir = dataDir().join("runtime").join(format!("{:016x}", digest(kSidecarBytes)));
    let target = dir.join(kSidecarName);
    let reusable = fs::metadata(&target)
        .map(|meta| meta.len() as usize == kSidecarBytes.len())
        .unwrap_or(false);
    if reusable {
        return Ok(target);
    }
    fs::create_dir_all(&dir).map_err(|err| format!("创建运行目录失败 {}: {err}", dir.display()))?;
    let staging = dir.join(format!("{}.tmp", kSidecarName));
    fs::write(&staging, kSidecarBytes).map_err(|err| format!("释放后端失败: {err}"))?;
    #[cfg(unix)]
    {
        fs::set_permissions(&staging, fs::Permissions::from_mode(0o755))
            .map_err(|err| format!("设置后端权限失败: {err}"))?;
    }
    fs::rename(&staging, &target).map_err(|err| format!("落盘后端失败: {err}"))?;
    Ok(target)
}

fn freePort() -> Result<u16, String> {
    let listener = TcpListener::bind((kHost, 0)).map_err(|err| format!("找不到空闲端口: {err}"))?;
    let port = listener.local_addr().map_err(|err| format!("读取端口失败: {err}"))?.port();
    Ok(port)
}

fn probe(port: u16) -> bool {
    let Ok(mut stream) = TcpStream::connect((kHost, port)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));
    if stream
        .write_all(b"GET /api/state HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return false;
    }
    let mut buf = [0u8; 64];
    match stream.read(&mut buf) {
        Ok(n) => buf[..n].windows(3).any(|chunk| chunk == b"200"),
        Err(_) => false,
    }
}

fn waitReady(port: u16) -> bool {
    let deadline = Instant::now() + kReadyTimeout;
    while Instant::now() < deadline {
        if probe(port) {
            return true;
        }
        thread::sleep(Duration::from_millis(150));
    }
    false
}

fn spawnSidecar(binary: &Path, port: u16) -> Result<Child, String> {
    let logPath = dataDir().join("panel.log");
    let log = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&logPath)
        .map_err(|err| format!("打开日志失败 {}: {err}", logPath.display()))?;
    let logErr = log.try_clone().map_err(|err| format!("复制日志句柄失败: {err}"))?;
    Command::new(binary)
        .env("DUMMY_PANEL_PORT", port.to_string())
        .env("DUMMY_PANEL_HOST", kHost)
        .stdin(Stdio::null())
        .stdout(Stdio::from(log))
        .stderr(Stdio::from(logErr))
        .spawn()
        .map_err(|err| format!("启动后端失败 {}: {err}", binary.display()))
        .map(|child| {
            kSidecarPid.store(child.id() as i32, Ordering::SeqCst);
            child
        })
}

fn stopSidecar(child: &mut Child) {
    kSidecarPid.store(0, Ordering::SeqCst);
    if let Ok(Some(_)) = child.try_wait() {
        return;
    }
    #[cfg(unix)]
    {
        unsafe {
            libc::kill(child.id() as i32, libc::SIGTERM);
        }
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = child.try_wait() {
                return;
            }
            thread::sleep(Duration::from_millis(60));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
    #[cfg(windows)]
    {
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn launchBackend(slot: &Arc<Mutex<Option<Child>>>) -> Result<u16, String> {
    let binary = runtimeBinary()?;
    let port = freePort()?;
    let child = spawnSidecar(&binary, port)?;
    *slot.lock().unwrap() = Some(child);
    if !waitReady(port) {
        stopBackend(slot);
        return Err(format!(
            "后端在 {} 秒内没有就绪，日志见 {}",
            kReadyTimeout.as_secs(),
            dataDir().join("panel.log").display()
        ));
    }
    Ok(port)
}

fn stopBackend(slot: &Arc<Mutex<Option<Child>>>) {
    let child = slot.lock().unwrap().take();
    if let Some(mut child) = child {
        stopSidecar(&mut child);
    }
}

fn showFailure(handle: tauri::AppHandle, message: String) {
    let windowHandle = handle.clone();
    let _ = handle.run_on_main_thread(move || {
        let Ok(window) = tauri::WindowBuilder::new(
            &windowHandle,
            "main",
            tauri::WindowUrl::App("index.html".into()),
        )
        .title(kTitle)
        .inner_size(900.0, 520.0)
        .center()
        .build() else {
            return;
        };
        let text = serde_json::to_string(&message).unwrap_or_else(|_| "\"\"".into());
        let _ = window.eval(&format!("window.showFailure && window.showFailure({text})"));
    });
}

fn main() {
    #[cfg(unix)]
    installSignalHandlers();
    let slot: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    let setupSlot = slot.clone();
    let runSlot = slot.clone();
    let app = tauri::Builder::default()
        .setup(move |app| {
            let handle = app.handle();
            thread::spawn(move || match launchBackend(&setupSlot) {
                Ok(port) => {
                    let url = format!("http://{}:{}/", kHost, port);
                    let windowHandle = handle.clone();
                    let _ = handle.run_on_main_thread(move || {
                        let Ok(parsed) = url::Url::parse(&url) else {
                            eprintln!("bad url {url}");
                            return;
                        };
                        if let Err(err) = tauri::WindowBuilder::new(
                            &windowHandle,
                            "main",
                            tauri::WindowUrl::External(parsed),
                        )
                        .title(kTitle)
                        .inner_size(1440.0, 900.0)
                        .min_inner_size(1080.0, 680.0)
                        .center()
                        .build()
                        {
                            eprintln!("create window failed: {err}");
                        }
                    });
                }
                Err(message) => {
                    eprintln!("{message}");
                    showFailure(handle, message);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Dummy Panel");
    app.run(move |_handle, event| {
        if let tauri::RunEvent::ExitRequested { .. } | tauri::RunEvent::Exit = event {
            stopBackend(&runSlot);
        }
    });
}
