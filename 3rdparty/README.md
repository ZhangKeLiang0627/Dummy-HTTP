# 3rdparty

这个目录只放一件东西：固件仓库里那套 **CLI-Tool**，也就是 `server.py` 唯一的外部依赖 `fibre`
（USB 通讯层，PyPI 上没有这个包）。

放进来的原因很简单——原来 `server.py` 默认去 `/mnt/share/.../3.Software/CLI-Tool` 找它，
换台机器就得自己设 `DUMMY_CLI_PATH`。现在 clone 完直接 `python server.py` 就能跑。

## 来源

| 项 | 值 |
| --- | --- |
| 上游仓库 | https://github.com/peng-zhihui/Dummy-Robot |
| 路径 | `3.Software/CLI-Tool` |
| 快照 commit | `84453f1391c4442b5387a799571b7f67418afa2d`（2022-10-21） |

## 收录范围

只搬了跑起来必需的部分，原 `CLI-Tool` 里另外两样东西没有带：

| 没带 | 原因 |
| --- | --- |
| `zadig-2.5.exe`（4.9 MB） | Windows 下的 libusb 驱动安装器，本仓库已经只保留 Linux / macOS |
| `fibre/**/__pycache__` | 字节码缓存，不参与版本管理 |

带过来的：

- `fibre/` — USB / 串口 / TCP / UDP 传输层和 fibre 协议，`server.py` 直接 import 的就是它
- `ref_tool/`、`run_shell.py`、`_addition/` — 上游的交互式 CLI（`python run_shell.py`）。
  校准、恢复出厂、改节点号这类面板里刻意不提供入口的操作，走这里做

## 怎么用自己那份

想换成自己完整的固件仓库（比如改过 fibre），把环境变量指过去就行，优先级高于这个目录：

```bash
export DUMMY_CLI_PATH=/opt/Dummy/3.Software/CLI-Tool
```

## 更新方式

上游 fibre 更新后，重新覆盖一份、不要把 `__pycache__` 带进来：

```bash
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude 'zadig-2.5.exe' \
  "$DUMMY_CLI_PATH"/{fibre,ref_tool,_addition,run_shell.py} 3rdparty/CLI-Tool/
```

## 授权

上游 `Dummy-Robot` 仓库根目录没有附 LICENSE 文件；`fibre` 最早来自 ODrive 的 fibre 实现（MIT）。
本仓库对外分发前建议先确认这两者的授权是否与你的用途相容。
