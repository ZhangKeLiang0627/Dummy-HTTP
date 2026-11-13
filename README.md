# Dummy-HTTP

Dummy V2 六轴机械臂的网页控制台。后端是一层跑在 Linux 上的 HTTP 服务，把 fibre 的 USB 接口包装成 REST，前端是单页 HTML，带 3D 姿态镜像。

## 结构

| 文件 | 作用 |
| --- | --- |
| `server.py` | HTTP 服务 + fibre 会话，端口 8770 |
| `index.html` | 单页前端（关节卡片、参数、日志、3D 视图） |
| `three.min.js` | three.js r160，本地托管，不依赖外网 |
| `panel_model.bin` | 3D 镜像的网格数据（gzip 后的量化三角面，随页面从 `/model.bin` 拉取） |
| `deploy.py` | 上传到目标机并重启服务 |
| `restart_remote.py` | 只重启不传文件 |
| `start.sh` | 目标机本地启动脚本 |
| `relay.py` / `relay.bat` | 把本机 8771 转发到目标机 8770 |
| `win_probe.py` / `win/` | Windows 侧 USB 枚举与 fibre 直连诊断 |

## 运行

目标机需要 fibre 库和机械臂 USB 访问权限：

```sh
udevadm 规则：SUBSYSTEM=="usb", ATTR{idVendor}=="1209", ATTR{idProduct}=="0d32", \
  MODE="0666", ENV{ID_MM_DEVICE_IGNORE}="1"
```

```sh
python3 server.py          # 默认 0.0.0.0:8770
```

浏览器打开 `http://<目标机 IP>:8770`。

## 部署

`deploy.py` 和 `restart_remote.py` 通过 SSH/SFTP 工作，目标机参数走环境变量，或写在同目录的
`panel_vm.env`（已在 `.gitignore` 里）：

```
DUMMY_VM_HOST=192.168.28.130
DUMMY_VM_USER=hugokkl
DUMMY_VM_PASSWORD=...
DUMMY_VM_PANEL_DIR=/path/to/panel
DUMMY_VM_PYTHON=/path/to/python3
```

```sh
python deploy.py            # 上传 server.py / index.html / three.min.js 并重启
python deploy.py --coords   # 同时重置 panel_joints.json 的显示偏移
```

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/state` | 全部关节角度、限位、温度外的运行状态、日志尾 |
| POST | `/api/move` | `{targets:[{joint,deg,speedDeg}], fast}`，按 deg/s 下发位置；`fast` 只下发不等待回读 |
| POST | `/api/jog` | `{targets:[{joint,delta}]}` 增量点动 |
| POST | `/api/enable` | `{enable,joints}` 逐关节使能/失能 |
| POST | `/api/home` | 单关节回 L 位 |
| POST | `/api/homeall` | 全部回原点（带 J4 分段保护） |
| POST | `/api/alignrest` | 把当前位置对齐到固件 rest 角 |
| POST | `/api/param` | 白名单参数写入（电流、速度、PID 等） |
| POST | `/api/resetcoords` | 清空显示偏移 |
| POST | `/api/reconnect` | 重新枚举 USB 设备 |
| POST | `/api/clearlog` | 清日志 |

## 两点设计约束

**方法白名单。** `kForbiddenMethods` 拦住会覆盖 EEPROM 标定成果的调用（`do_calibration`、`apply_home_offset`、`erase_configs`、`reboot`、`set_node_id`），这些入口直接返回 403，面板不提供任何调用路径。

**限位只有一处。** 面板走 `set_position_with_time`（电机圈数 + 电机 rev/s），绕过固件 `MoveJ` 的限位校验，所以 `limitsOf()` 返回的固件限位是唯一软限位，方向与减速比必须和固件 `dummy_robot.cpp` 的构造参数完全一致。

**3D 视图。** 正向运动学照抄固件 `6dof_kinematic.cpp` 的 `SolveFK`：关节角入口为 `motor.angle + REST_POSE`，每轴 `Rz(q)·Rx(alpha)`，`alpha = [-90,0,90,-90,90,0]`。关节板方向参数改动后，`kFkSign` 需要跟着改。

`kFkDhHome` 的后三项（J4/J5/J6）取值 `[-180, 180, -180]`，等于 `panel_model.bin` 网格烘焙时的姿态。这三项必须与模型一致：改错会让腕部整体绕轴翻 180°，表现成 J5/J6 反向、J4 与 J5 之间断开一截。前三项 `[0, -90, 90]` 对应设备 raw=0 的折叠姿态，不要动。

**拖动试教。** 点 3D 视图左下角的「拖动试教」后，每个关节上会出现一圈半透明的环；按住环拖动，模型和实体臂同步转，松手即停在当前位置，不需要再点「转到」。

- 环的法线就是该关节的转轴（取 `node.parent` 的世界 Z），所以拖动的旋转方向就是关节的真实转向；`Δraw = Δangle / kFkSign[i]`。
- 拖动时按 `kTeachFlushMs`（90ms）节流 POST `/api/move`，带 `fast:true`，服务端只下发不 sleep、不回读，也不写逐条日志，否则 6Hz 回读会把响应拖到 150ms 以上。
- 下发量是 `deg = raw + offset`。模型和 `/api/state` 里的 `raw` 是同一套坐标，`offset` 只存在于下发侧，混用会让机械臂跑到错误角度。
- 松手后 2.5s 内模型保持拖动目标不动，等实体角度追上来再切回真实回读，避免手臂还没到位、模型先弹回去。
- 服务端保护照常生效：J3 离原点不足 15° 时 J4 拖不动，越限或保护拒绝时前端会弹提示并结束本次拖动。
- 关闭设备或断开 USB 时自动退出试教模式。

