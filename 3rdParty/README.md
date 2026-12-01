# 3rdParty

这里只放一样东西：`fibre`，`server.py` 唯一的外部依赖——USB / 串口 / TCP / UDP 的通讯层。
它不在 PyPI 上，所以直接连同源码一起收进来，**clone 完不用再去别处找路径**。

## 来源

| 项 | 值 |
| --- | --- |
| 上游仓库 | https://github.com/odriverobotics/ODrive （原 `madcowswe/ODrive`） |
| 上游路径 | `Firmware/fibre/python` |
| 中转仓库 | https://github.com/peng-zhihui/Dummy-Robot |
| 中转路径 | `3.Software/CLI-Tool/fibre` |
| 本次快照 | Dummy-Robot `84453f1391c4442b5387a799571b7f67418afa2d`（2022-10-21） |

`fibre` 是 ODrive 那套 fibre 协议在 PC 侧的实现，Dummy-Robot 的固件把它用在了机械臂主控上，
`server.py` 通过 `fibre.find_any(path='usb')` 拿到设备对象树（`robot.joint_1` 到 `joint_6`）。

## 授权

**MIT**，Copyright (c) 2016-2018 ODrive Robotics，全文见 [`fibre/LICENSE.md`](fibre/LICENSE.md)。

MIT 要求分发时保留版权声明和许可声明，所以 `LICENSE.md` 必须跟着 `fibre/` 一起走，别删。

## 只收了 fibre

固件仓库里的 `CLI-Tool` 除了 `fibre` 还有 `ref_tool/`、`run_shell.py`、`_addition/`
（上游那套交互式 CLI）和 `zadig-2.5.exe`（Windows 驱动安装器）。这些**这份代码一个都用不到**，
所以没有收进来：

| 没带 | 原因 |
| --- | --- |
| `ref_tool/`、`run_shell.py`、`_addition/` | 面板不需要；且上游 Dummy-Robot 仓库没有 LICENSE 文件（GitHub API 返回 `license: null`），属「保留所有权利」，不适合随本仓库分发 |
| `zadig-2.5.exe`（4.9 MB） | Windows 下装 libusb 驱动用的，本仓库只支持 Linux / macOS |

需要做校准、恢复出厂、改 CAN 节点号这类面板刻意不提供入口的操作时，用本地完整的固件仓库跑：

```bash
export DUMMY_CLI_PATH=/opt/Dummy/3.Software/CLI-Tool
python /opt/Dummy/3.Software/CLI-Tool/run_shell.py
```

## 更新这份 fibre

`server.py` 会优先用 `DUMMY_CLI_PATH`，没有才回落到这个目录。要换新版本就直接覆盖：

```bash
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude 'LICENSE.md' \
  "$DUMMY_CLI_PATH/fibre/" 3rdParty/fibre/
```

覆盖完确认 `3rdParty/fibre/LICENSE.md` 还在。
