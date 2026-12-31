<p align="center">
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0B1220,100:2563EB&height=200&section=header&text=Dummy-HTTP&fontSize=96&fontColor=ffffff&animation=fadeIn&fontAlignY=45&desc=Ubuntu%20%7C%20fibre%20%7C%20three.js&descAlignY=68&descSize=20" alt="Dummy-HTTP" width="100%" />
</p>

<h1 align="center">Dummy-HTTP</h1>

<p align="center">
Dummy V2 六轴机械臂的网页控制台。<br/>
Ubuntu 上跑一个 Python 进程，把 fibre 的 USB 接口包成 REST；浏览器打开就是六轴点动、逆解、
3D 姿态镜像和灯环控制。
</p>

> **桌面版（推荐）**：`desktop/` 提供免安装单文件桌面应用，双击即用，不需要浏览器与 Python 环境。
> 纯 Web 部署形态冻结在 `legacy/web-panel` 分支。

---

## 截图

<img src="docs/panel-overview.png" width="100%" />

<details>
<summary>整页截图（位姿、灯环、零点、参数、日志）</summary>
<br/>
<img src="docs/panel-full.png" width="100%" />
</details>

## 功能

- **六轴控制**：实时角度、单轴点动、绝对角下发、逐关节使能/失能、回零点，全部带软限位
- **零点写入**：把当前姿态记成基准角，逐关节或整臂一次写完（固件 `apply_home_offset`）
- **逆解**：填 XYZ + 欧拉角 → 固件 `move_l()` 出解执行；上方常显固件 DH 正解出的当前位姿
- **3D 镜像**：直接加载 `urdf/` 下的 URDF + STL，按固件角度驱动模型，支持拖动试教；
  栏底那行 `TCP X/Y/Z 离基座` 与上方位姿同源，都是固件 DH 正解
- **目标影子（ghost）**：前端先用同一套 DH 参数逆解出目标关节角，在目标处落一个半透明青色孪生，
  两个 TCP 小球之间连一条剩余距离线。三个入口都会点亮影子：改位姿栏的 XYZ / ABC、
  点「取当前位置」、点「移动到此位姿」。前两个是预览模式，影子停在目标位置不动，
  直到下次改数或点 3D 栏的「消除影子」；「移动到此位姿」则让实线臂跟着真机走过去，
  到位 0.4 s 后影子淡出。逆解在浏览器里算，不下发、不占服务端
- **定点姿态扫描**：把工具尖钉在一个点上，只让姿态摆动，整条臂绕它转。
  填圆心 XYZ + 基准 ABC + 锥角 θx/θy（相等是正圆，不等是椭圆）+ 自转 + 扫掠角
  （360° 走整圈，小于 360° 就左右来回摆）。前端逐点逆解并做四项体检：
  关节限位、相邻点跳变、FK 回代尖端漂移、峰值角速度，结论分「可以跑 / 勉强能跑 / 别跑」。
  3D 栏同步画出橙色锥面和半透明琥珀色臂，可暂停逐帧看。
  **只做几何预演，不下发任何运动指令**；锥顶红点是固件 DH 解出的 TCP，
  URDF 外观模型的末端和它有固定偏差，画了一条引导线相连，看数字以红点为准
- **RGB 灯环**：开关 + 六种固件预设模式（彩虹 / 呼吸 / 闪烁 / 红 / 绿 / 蓝）
- **参数写入**：电流限幅、速度、加速度、DPC 四项 PID，写进电机 EEPROM
- **拦截记录**：会覆盖标定成果的调用一律 403，命中次数显示在面板上

## 环境要求

| 项 | 要求 |
| --- | --- |
| 系统 | Ubuntu 20.04 / 22.04（其他发行版同理）；macOS 14+ 实测可跑 |
| Python | 3.8 及以上 |
| 机械臂 | Dummy V2 主控，USB CDC，`VID:PID = 1209:0d32` |
| 浏览器 | Chrome / Edge，3D 视图需要 WebGL |
| 依赖 | `pyusb`、`pyserial`（pip 装）；`fibre` 已内置在 `3rdParty/`（MIT） |
| 系统库 | **`libusb`**，pip 装不出来：Ubuntu `libusb-1.0-0`，macOS `brew install libusb` |

Ubuntu 走下面的[部署](#部署)，macOS 直接跳到[在 macOS 上部署](#在-macos-上部署)。

## 部署

### 1. 装依赖

```bash
git clone https://github.com/ZhangKeLiang0627/Dummy-HTTP.git
cd Dummy-HTTP
pip install -r requirements.txt     # pyusb + pyserial
```

`server.py` 自己只用标准库，USB 那层靠 `fibre`——它不在 PyPI 上，所以仓库把上游 CLI-Tool 里
唯一用得上的那个包放在了 `3rdParty/fibre`，**拉下来就能直接跑，不用再去别处找路径**。

但 `pyusb` 只是个壳，真正跟 USB 说话的是系统的 **libusb**，它 pip 装不出来：

```bash
# Ubuntu：python3-usb 会把它作为依赖带上；单独装也行
sudo apt install -y libusb-1.0-0

# macOS：brew 里才有（系统不自带 /usr/lib/libusb-1.0.dylib）
brew install libusb
```

差这个库的表现是面板顶栏一直「连接失败」，日志里是 `NoBackendError`——fibre 本身能 import，
`find_any` 拿不到后端。`python -c "import usb.backend.libusb1 as l; print(l.get_backend())"`
打印 `None` 就是它没装。

想换成自己那份完整固件仓库（比如改过 fibre），用环境变量覆盖，优先级高于内置的那份：

```bash
export DUMMY_CLI_PATH=/opt/Dummy/3.Software/CLI-Tool
```

这个变量在启动前存在就行，写进 systemd 或 `start.sh` 都可以。

### 2. USB 权限

```bash
sudo tee /etc/udev/rules.d/60-dummy-ref.rules > /dev/null <<'EOF'
SUBSYSTEM=="usb", ATTR{idVendor}=="1209", ATTR{idProduct}=="0d32", MODE="0666", ENV{ID_MM_DEVICE_IGNORE}="1"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
```

写完把 USB 拔插一次。

`ENV{ID_MM_DEVICE_IGNORE}="1"` 不能省。Ubuntu 默认跑 ModemManager，会把这个 CDC 设备当成
上网卡去拨号，接口被它抢走，表现就是 `find_any` 一直超时、面板顶栏显示「连接失败」。

**macOS 不用做这一步**：没有 udev，也没有 ModemManager。设备是 3 接口复合设备，
其中 `bInterfaceClass=0x00 / bInterfaceSubClass=0x01` 那个 vendor 接口（注释里叫
`ODrive Communication`）macOS 不绑驱动，fibre 优先选的就是它，libusb 可以直接 claim。

### 3. 启动

```bash
python3 server.py                            # 前台，Ctrl-C 退出
./start.sh                                   # 后台，日志写 panel.log
PYTHON=/opt/conda/bin/python3 ./start.sh     # 换解释器
./start.sh stop                              # 停掉后台那个
```

`start.sh` 两个平台通用：重复执行会先停掉旧实例再起新的，PID 记在 `.panel.pid`，
起完顺手请求一次首页，打印 `自检 HTTP 200` 才算真起来了。`PORT` / `LOG` / `PIDFILE`
都能用环境变量覆盖。

Linux 下监听 `0.0.0.0:8770`，浏览器打开 `http://<机器 IP>:8770`。端口在 `server.py`
顶部的 `kPort`，改完记得同步 `deploy.py` 里回读用的地址。

### 4. 开机自启（可选）

```bash
sudo tee /etc/systemd/system/dummy-panel.service > /dev/null <<'EOF'
[Unit]
Description=Dummy V2 web panel
After=network.target

[Service]
WorkingDirectory=/opt/dummy-http
Environment=DUMMY_CLI_PATH=/opt/Dummy/3.Software/CLI-Tool
ExecStart=/usr/bin/python3 server.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now dummy-panel
```

## 在 macOS 上部署

上面那套是 Ubuntu 的写法，Mac 上多了 brew 的 `libusb`，少了 udev / ModemManager / systemd。
下面是完整流程，Apple Silicon（arm64）实测通过，四步走完就能开页面。

### 1. 拿代码

```bash
git clone https://github.com/ZhangKeLiang0627/Dummy-HTTP.git
cd Dummy-HTTP
```

### 2. 装依赖

```bash
# 1) libusb —— pyusb 只是个壳，真正跟 USB 说话的是它，pip 装不出来
brew install libusb

# 2) Python 3.8 以上，用 conda 建个独立环境（名字随意，这里叫 dummy）
conda create -y -n dummy python=3.11
conda activate dummy

# 3) 仓库里那两个 pip 包（在仓库根目录执行）
pip install -r requirements.txt
```

装完先自检，这一步能挡掉后面「面板一直连接失败」的坑：

```bash
python -c "import usb.backend.libusb1 as l; print(l.get_backend())"
# 正常：<usb.backend.libusb1._LibUSB object at 0x...>
# 异常：None —— libusb 没装上，回去 brew install libusb
```

### 3. 启动

```bash
python server.py
```

**不用设 `DUMMY_CLI_PATH`**，`fibre` 已经在 `3rdParty/fibre` 里，代码默认就在那儿找。
看到这一行就成了：

```
dummy-panel listening on 0.0.0.0:8770
```

浏览器打开 `http://127.0.0.1:8770`。想后台跑，用同一个 `start.sh`（Mac 也能用）：

```bash
PYTHON=$(which python) ./start.sh    # 后台启动，日志写 panel.log，PID 记在 .panel.pid
./start.sh stop                      # 停掉
```

停：前台 `Ctrl-C`；后台用 `./start.sh stop`。

### 4. Mac 上几个跟 Ubuntu 不一样的地方

| 事项 | macOS 上的情况 |
| --- | --- |
| udev 规则 | **不用做**，Mac 没有 udev |
| ModemManager 抢接口 | **不用管**，Mac 没有这个服务；fibre 走的是 `0x00/0x01` 那个 vendor 接口，系统不绑驱动 |
| `start.sh` | **能用**，已经去掉了 `setsid`（改成 `nohup`），两个平台通用 |
| 防火墙 | 首次启动可能弹「是否允许 python 接受传入网络连接」，要点允许，否则只有本机能打开 |
| 多出来的串口节点 | 设备还会产生 `/dev/cu.usbmodem*`（CDC 那两对接口被 `AppleUSBCDC` 占了），**不用管**，fibre 不走它 |
| 开机自启 | 没有 systemd，需要的话自己写 `launchd` plist，或简单点用「登录项」 |

### 5. 排查顺序

按这个顺序查，能定位到到底卡在哪一层：

```bash
# 1) libusb 后端在不在（打印 None 就是 brew install libusb 没做）
python -c "import usb.backend.libusb1 as l; print(l.get_backend())"

# 2) 设备在不在总线上（插好、上电后应该是 1209:0d32）
python - <<'PY'
import usb.core
devs = list(usb.core.find(find_all=True))
print('USB 设备数:', len(devs))
for d in devs:
    print('  %04x:%04x' % (d.idVendor, d.idProduct))
print('目标设备在不在:', any(d.idVendor == 0x1209 and d.idProduct == 0x0D32 for d in devs))
PY
```

第 2 步的纯 shell 替代是 `ioreg -p IOUSB -w0`——设备会作为子节点挂在 XHCI 控制器下面。
注意 `ioreg` 里的 `idVendor` 是十进制（0x1209 = 4617），直接 grep `1209` 找不到；
另外 **`system_profiler SPUSBDataType` 在 Apple Silicon 上可能是空的**，别拿它当判据。

接着看 fibre 能不能真的连上并读到角度：

```bash
python - <<'PY'
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), '3rdParty'))
import fibre
dev = fibre.find_any(path='usb', timeout=10, logger=fibre.Logger(verbose=True))
print('serial:', getattr(dev, 'serial_number', '?'))
dev.robot.joint_all.update_angle()
print([round(float(getattr(dev.robot, 'joint_%d' % n).angle), 2) for n in range(1, 7)])
PY
```

面板那边对应的状态在 `http://127.0.0.1:8770/api/state`：`status` 是 `connected` 才算通了。
`errorMessage` 里写着 `NoBackendError` 是第 1 步的问题；`TimeoutError` 多半是线没插好，
或者设备被别的进程占着（一个 USB 同时只能有一个进程连，旧的 `server.py` 要先 `pkill`）。
## 从开发机推送

`deploy.py` 走 SSH/SFTP 传文件：`server.py`、`index.html`、`three.min.js`、`panel_model.bin`
逐个覆盖，`urdf/` 整个目录递归同步（按文件大小比对，没变就跳过），然后杀掉旧进程、后台重启、
回读一次 `/api/state` 把六轴角度打在屏幕上。

参数走环境变量，或写在同目录的 `panel_vm.env`（已在 `.gitignore` 里）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DUMMY_VM_HOST` | `192.168.28.130` | 目标机地址 |
| `DUMMY_VM_USER` | `hugokkl` | SSH 用户 |
| `DUMMY_VM_PASSWORD` | 无 | SSH 密码，必填 |
| `DUMMY_VM_PANEL_DIR` | 固件仓库下的 `CLI-Tool/panel` | 部署目录 |
| `DUMMY_VM_PYTHON` | conda 的 `python3` | 远端解释器 |

```bash
pip3 install paramiko       # 开发机只需要这一个
python deploy.py            # 同步 + 重启
python deploy.py --coords   # 顺带把 panel_joints.json 的显示偏移清回 0
```

`deploy.py` 不覆盖运行期生成的 `panel_joints.json` 和 `panel_params.json`，升级不会丢偏移。

## 注意事项

1. **别把面板扔公网。** 没有登录、没有鉴权，一个 POST 就能让机械臂动起来，只在可信内网里跑。
2. **先固定底座再上电。** 连上后面板显示的角度来自固件，摆位前确认臂周围没人没东西。
3. **失能关节不动。** 卡片变黄就是失能，位置环不工作，先点「使能」再点动。
4. **逆解之后单轴还能用。** `move_l()` 会打开固件的六轴控制环，面板随后主动把它切到待命
   （`command_mode 4`），这时 OLED 上显示 `TUN` 属正常；再点一次逆解会切回去。
5. **写零点会改 EEPROM。** 底部「J1~J6 写零点」走固件 `apply_home_offset()`，只平移
   `encoderHomeOffset`，不碰编码器标定表、不碰电流和 PID，写的时候电机不动。
   前提是关节已经摆在它的基准姿态（J1 0° · J2 -75° · J3 180° · J4/J5/J6 0°），
   写完读数立刻跳到基准值，摆错了只能重新摆正再写一次。
6. **参数没有回读。** 固件 CAN 命令表 `0x11~0x1B` 全是「设置并存储」，没有查询命令。
   页面显示的是默认值或上次写入值，不是从板子读回来的。
7. **一个 USB 只能有一个进程连。** 重启前先 `pkill -f server.py`，否则新进程连不上设备。
8. **掉线不用重启服务。** 拔插 USB 后在页面右上角点「重新连接」。
9. **位姿和镜像 TCP 是同一套口径。** 上方 XYZ/A/B/C 和 3D 栏下面那行 `TCP X/Y/Z 离基座`
   都走页面的 `solveKinFk()`（固件 DH，`REST_POSE` 零位），跟固件 `move_l()` 同一口径，
   取当前位姿再填回去能回到同一处。3D 模型本身是 URDF 骨架，腕段 62.5 mm，固件 DH 是
   75.5 mm，模型尖端会比这组数字少 1~2 cm——**看数字，别拿模型尖对数字**。
10. **3D 视图第一次慢。** 要拉 32 MB 的 URDF + STL，之后走浏览器缓存。
11. **防火墙。** 局域网访问要放行端口：`sudo ufw allow 8770/tcp`。

## 目录结构

```
Dummy-HTTP/
├── server.py           HTTP 服务 + fibre 会话，端口 8770
├── index.html          单页前端：关节卡片、位姿、灯环、参数、日志、3D
├── three.min.js        three.js r160，本地托管，不走 CDN
├── urdf/               URDFDummy4.urdf + meshes/*.STL，3D 镜像的真模型
├── panel_model.bin     简化网格，URDF 加载失败时兜底
├── 3rdParty/fibre/     USB 通讯层，MIT（见 3rdParty/fibre/LICENSE）
├── requirements.txt    pyusb / pyserial
├── docs/               README 截图
├── deploy.py           推送到目标机并重启
├── restart_remote.py   只重启，不传文件
├── start.sh            本地后台启动脚本，Ubuntu / macOS 通用
└── desktop/            桌面版：Tauri 壳 + 内嵌 Python 后端，见 desktop/README.md
```

## 第三方代码

`3rdParty/fibre` 是 ODrive 的 fibre 协议 PC 端实现，Dummy-Robot 的固件把这套协议用在了机械臂主控上，
本仓库只取了它的 Python 包：

| 项 | 值 |
| --- | --- |
| 上游 | https://github.com/odriverobotics/ODrive ，`Firmware/fibre/python` |
| 中转 | https://github.com/peng-zhihui/Dummy-Robot ，`3.Software/CLI-Tool/fibre` |
| 快照 | Dummy-Robot `84453f1`（2022-10-21） |
| 许可 | MIT，Copyright (c) 2016-2018 ODrive Robotics，全文见 `3rdParty/fibre/LICENSE` |

MIT 要求分发时保留版权声明与许可声明，所以 `3rdParty/fibre/LICENSE` 不要删。
上游 `Dummy-Robot` 仓库本身没有 LICENSE 文件，它的 `ref_tool/`、`run_shell.py` 因此没有收进来。

## 接口

命名按「动词 + 对象」：`move*` 一定会动物理手臂，`set*` 只写配置或开关，
`applyhomeoffset` 是唯一写 EEPROM 的动作。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/state` | 全量状态：六轴、参数、日志尾、拦截计数 |
| POST | `/api/movejoints` | `{targets:[{joint,targetDeg,degPerSec}],skipReadback}` 关节空间绝对角；`skipReadback` 只下发不等回读 |
| POST | `/api/jog` | `{targets:[{joint,deltaDeg}]}` 增量点动 |
| POST | `/api/movepose` | `{x,y,z,a,b,c}` 逆解到指定位姿，走固件 `move_l()`；XYZ 单位 mm，A/B/C 是欧拉角（deg），顺序与固件 `Pose6D` 一致：A 绕 X、B 绕 Y、C 绕 Z |
| POST | `/api/movehome` | 六轴移到基准角，带 J3/J4 干涉分段保护 |
| POST | `/api/applyhomeoffset` | `{joints}` 把当前姿态记成该关节基准角（`apply_home_offset`，写 EEPROM） |
| POST | `/api/setenable` | `{joints,enabled}` 逐关节使能 / 失能 |
| POST | `/api/setparam` | `{joints,name,value}` 白名单参数写入 |
| POST | `/api/setrgb` | `{enabled,mode}`，mode 0~5 |
| POST | `/api/cleardisplayoffset` | 清空面板显示偏移，只改显示，不碰设备 |
| POST | `/api/reconnect` | 重新枚举 USB 设备 |
| POST | `/api/clearlog` | 清空日志 |

`/api/state` 里每个关节的字段：

| 字段 | 含义 |
| --- | --- |
| `displayDeg` | 面板显示的角，等于 `firmwareDeg + displayOffset` |
| `firmwareDeg` | 固件原始读数 |
| `displayOffset` | 面板显示偏移，只影响显示和下发换算 |
| `homeDeg` | 基准角，也就是「回零点」的目标角 |
| `overDeg` | 超出限位的度数，0 表示在范围内 |
| `lo` / `hi` | 固件限位下限 / 上限 |

## 安全红线

`server.py` 里的 `kForbiddenMethods` 拦住会毁掉标定成果的调用——编码器校准 `do_calibration`、
整臂零点标定流程 `calibrate_home_offset`、恢复出厂 `erase_configs`、关节板重启 `reboot`、
改 CAN 节点号 `set_node_id`、直接给电流或速度。方法名不在白名单里直接拒绝；路径层面还放了
`/api/calibrate`、`/api/eraseconfigs`、`/api/reboot`、`/api/setnodeid` 四个诱饵，命中返回 403
并在日志里记一条 BLOCKED。

面板上唯一会写 EEPROM 的动作是「写零点」（`applyhomeoffset` → 固件 `apply_home_offset`）：
只改 `encoderHomeOffset`，把当前姿态定义成基准角，不动编码器标定表、不动电流、不动 PID，
确认框有二次确认。校准、恢复出厂、重启这些只能本人用 fibre 的 CLI 做，面板不提供入口。

`/api/setparam` 是白名单：只放电流限幅、速度、加速度和 DPC 四项 PID，`set_current`、
`set_velocity` 这类绕过位置环的命令永远进不来。

<p align="center">
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:2563EB,100:0B1220&height=90&section=footer" alt="Dummy-HTTP" width="100%" />
</p>
