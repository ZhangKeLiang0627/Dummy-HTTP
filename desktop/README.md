# DummyPanel 桌面版

把 `server.py` + `index.html` 打包成双击即用的桌面软件，不需要装 Python 或开浏览器。

## 结构

```
desktop/
├── shell/                      Tauri 1 壳（Rust）
│   ├── src/main.rs             释放内嵌后端、拉起、等就绪、建窗口、退出收尾
│   ├── loading/index.html      启动占位页（后端起来前的窗口，也是失败提示页）
│   ├── icons/                  应用图标
│   └── binaries/               构建时放入 sidecar（不入库）
├── scripts/
│   ├── build-sidecar-linux.sh  PyInstaller 打后端单文件
│   └── build-shell-linux.sh    cargo 打壳（把 sidecar include_bytes! 进去）
└── dist/                       产物（不入库）
```

启动流程：壳把内嵌的后端按内容哈希释放到 `~/.local/share/dummy-panel/runtime/<hash>/`，挑一个空闲端口，以 `DUMMY_PANEL_HOST=127.0.0.1`、`DUMMY_PANEL_PORT=<port>` 拉起，轮询 `/api/state` 就绪后开窗口加载 `http://127.0.0.1:<port>/`。页面和 API 同源，`index.html` 不需要改动。退出时先发 SIGTERM 让后端停扫描、放 USB，等最多 3 秒再兜底。

## 为什么是 Tauri 1

Tauri 2 要求 WebKitGTK 4.1（Ubuntu 22.04+）。当前 Linux 构建机是 Ubuntu 20.04，只有 WebKitGTK 4.0，所以 Linux 端用 Tauri 1；Windows 端后续保持同一套 Rust 壳代码。

## 构建（Linux，Ubuntu 20.04 x86_64）

系统依赖：

```bash
sudo apt install libwebkit2gtk-4.0-dev libgtk-3-dev librsvg2-dev libsoup2.4-dev libssl-dev build-essential patchelf
```

Python 侧：`pyinstaller`、`pyusb`、`pyserial`（构建机上）。Rust 用 rustup 装的 stable 即可，不需要 Tauri CLI。

```bash
# 1. 后端单文件 → desktop/shell/binaries/dummy-panel-server-linux-x86_64
PYTHON=/home/hugokkl/miniconda3/bin/python3 sh desktop/scripts/build-sidecar-linux.sh

# 2. 壳 + 内嵌后端 → desktop/dist/dummy-panel
sh desktop/scripts/build-shell-linux.sh
```

产物：`desktop/dist/dummy-panel`，免安装单文件，拷走就能跑。

运行时要求：目标机有 `libwebkit2gtk-4.0-37`、`libgtk-3-0`（Ubuntu 20.04 桌面默认有）。USB 权限沿用 `README.md` 里的 udev 规则。

## 运行数据

| 内容 | Linux | Windows |
| --- | --- | --- |
| 可写配置（`panel_params.json`、`panel_joints.json`） | `~/.local/share/dummy-panel/` | `%LOCALAPPDATA%\dummy-panel\` |
| 释放出的后端缓存 | `~/.local/share/dummy-panel/runtime/<hash>/` | 同左 |
| 后端日志 | `~/.local/share/dummy-panel/panel.log` | 同左 |

## 调试

无显示器环境（VM 上验证界面）：

```bash
xvfb-run -n 99 -s "-screen 0 1440x900x24" env WEBKIT_DISABLE_COMPOSITING_MODE=1 ./desktop/dist/dummy-panel &
DISPLAY=:99 import -window root shot.png
```

环境变量 `DUMMY_PANEL_PORT`、`DUMMY_PANEL_HOST` 仍可用于直接跑 `server.py`（Web 模式），桌面壳自己会分配端口，不用传。

## Web 模式

纯 Web 部署形态保留在 `legacy/web-panel` 分支（冻结在 v1.0）；`main` 上 `server.py` 仍可单独运行，但仅作开发调试入口。
