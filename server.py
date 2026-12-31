import collections
import json
import math
import os
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

kFrozen = bool(getattr(sys, 'frozen', False))


def userDataDir():
    if sys.platform.startswith('win'):
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'dummy-panel')
    if sys.platform == 'darwin':
        return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'DummyPanel')
    base = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
    return os.path.join(base, 'dummy-panel')


def envInt(name, fallback):
    try:
        return int(os.environ.get(name, ''))
    except ValueError:
        return fallback


kHomeDir = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
kDataDir = userDataDir() if kFrozen else kHomeDir
if kDataDir != kHomeDir:
    os.makedirs(kDataDir, exist_ok=True)
# fibre 不在 PyPI 上，仓库把它整个放在 3rdParty/ 里（MIT，见 3rdParty/fibre/LICENSE），
# 拉下来就能跑。想用自己那份完整固件仓库的话，把 DUMMY_CLI_PATH 指过去即可覆盖。
kDefaultCliPath = os.path.join(kHomeDir, '3rdParty')
kCliPath = os.environ.get('DUMMY_CLI_PATH') or kDefaultCliPath
if os.path.isdir(kCliPath) and kCliPath not in sys.path:
    sys.path.insert(0, kCliPath)

try:
    import fibre
except ImportError as exc:
    sys.exit('加载 fibre 失败：%s\n查找路径 %s（用 DUMMY_CLI_PATH 可以指到别处，'
             '仓库内自带的就是这个 3rdParty/）\n依赖只差 pyusb 和 pyserial：'
             'pip install -r requirements.txt' % (exc, kCliPath))

kPort = envInt('DUMMY_PANEL_PORT', 8770)
kBindHost = os.environ.get('DUMMY_PANEL_HOST') or '0.0.0.0'
kPollSeconds = 0.05
kAngleSettleSeconds = 0.02
kConnectTimeoutSeconds = 18.0
kReconnectDelaySeconds = 3.0
kDefaultJointSpeedDeg = 10.0
kJointHomeSpeedDeg = 10.0
kJ4GuardGapDeg = 15.0
kJ4MoveEpsilonDeg = 0.5
kHomeOpenMarginDeg = 10.0
kJointSettleToleranceDeg = 2.0
kHomeWaitSlackRatio = 1.8
kHomeWaitSeconds = 6.0
kMinMotorSpeed = 0.03
kMaxMotorSpeed = 6.0
kManualMotionDeg = 1.00
kEnableQuietSeconds = 2.5
kOverToleranceDeg = 0.50
kCommandModeTargetPoint = 2
kCommandModeHold = 4
kRgbModeMin = 0
kRgbModeMax = 5
kScanHzDefault = 80
kScanMaxPoints = 1500
kScanMaxStepDeg = 8.0
kScanStartGapDeg = 25.0
kScanMinMoveDeg = 0.02
kScanSpeedMinDeg = 1.0
kScanSpeedMaxDeg = 45.0
kScanMaxLaps = 50
kScanMotorSpeedMax = 7.0
kScanMotorSpeedMin = 0.005
kScanTailSettleSec = 0.6
kScanDeadbandDeg = 0.002
kScanChannelPanel = 'panel'
kScanChannelFirmware = 'firmware'
kScanHzFirmware = 50
kFirmwareJointHome = [0.0, -73.0, 180.0, 0.0, 0.0, 0.0]
kFirmwareJointSpeedDefault = 30.0
kFirmwareJointSpeedPerDeg = 100.0 / 72.0
kFirmwareMinSpanDeg = 0.05
kParamsFile = os.path.join(kDataDir, 'panel_params.json')
kJointsFile = os.path.join(kDataDir, 'panel_joints.json')

kForbiddenMethods = {
    'do_calibration': '编码器校准，会重写编码器线性化表，标定失败电机直接失控',
    'calibrate_home_offset': '整臂零点标定流程：降到 0.5A、走位、写零点、然后 reboot，会覆盖已标好的原点',
    'erase_configs': '恢复出厂默认，一次清空电流限幅 / PID / 零点等全部配置',
    'reboot': '重启关节板，会重载 EEPROM 配置并让关节瞬间失能，机械臂会掉下来',
    'set_node_id': '改 CAN 节点号，改错之后主控再也找不到这个电机',
    'set_current': '直接给力矩电流，绕过位置环，容易撞坏机构',
    'set_velocity': '速度模式没有位置闭环，不做限位保护',
}

kDecoyPaths = {
    '/api/calibrate': 'do_calibration',
    '/api/eraseconfigs': 'erase_configs',
    '/api/reboot': 'reboot',
    '/api/setnodeid': 'set_node_id',
}

kScanBlockedPaths = {
    '/api/movejoints', '/api/jog', '/api/movepose', '/api/movehome',
    '/api/applyhomeoffset', '/api/setenable', '/api/setparam', '/api/cleardisplayoffset',
}

kJointStatic = {
    1: dict(inverse=False, reduction=50),
    2: dict(inverse=False, reduction=50),
    3: dict(inverse=False, reduction=50),
    4: dict(inverse=False, reduction=50),
    5: dict(inverse=False, reduction=50),
    6: dict(inverse=True, reduction=5),
}

kJointDefaults = {
    1: dict(lo=-170.0, hi=170.0, rest=0.0),
    2: dict(lo=-75.0, hi=90.0, rest=-75.0),
    3: dict(lo=0.0, hi=180.0, rest=180.0),
    4: dict(lo=-180.0, hi=180.0, rest=0.0),
    5: dict(lo=-120.0, hi=100.0, rest=0.0),
    6: dict(lo=-720.0, hi=720.0, rest=0.0),
}

kParamSpec = {
    'current_limit': dict(kind='float', unit='A', default=1.0, min=0.1, max=2.0),
    'velocity_limit': dict(kind='float', unit='rev/s', default=30.0, min=1.0, max=60.0),
    'acceleration': dict(kind='float', unit='rev/s2', default=100.0, min=1.0, max=2000.0),
    'dce_kp': dict(kind='int', unit='', default=200, min=0, max=2000),
    'dce_kv': dict(kind='int', unit='', default=80, min=0, max=2000),
    'dce_ki': dict(kind='int', unit='', default=300, min=0, max=2000),
    'dce_kd': dict(kind='int', unit='', default=250, min=0, max=2000),
    'enable_on_boot': dict(kind='bool', unit='', default=False),
    'enable_stall_protect': dict(kind='bool', unit='', default=False),
}


def defaultJointState():
    return {n: dict(displayOffset=0.0) for n in kJointDefaults}


def loadJointState():
    state = defaultJointState()
    try:
        with open(kJointsFile, 'r', encoding='utf-8') as handle:
            stored = json.load(handle)
    except Exception:
        return state
    for key, entry in stored.items():
        try:
            n = int(key)
        except ValueError:
            continue
        if n not in state or not isinstance(entry, dict):
            continue
        legacy = entry.get('displayOffset', entry.get('offset'))
        if legacy is not None:
            state[n]['displayOffset'] = float(legacy)
    return state


def saveJointState(state):
    try:
        with open(kJointsFile, 'w', encoding='utf-8') as handle:
            json.dump({str(n): entry for n, entry in state.items()}, handle, indent=2)
    except Exception:
        pass


def defaultParams():
    return {name: spec['default'] for name, spec in kParamSpec.items()}


def loadParams():
    try:
        with open(kParamsFile, 'r', encoding='utf-8') as handle:
            stored = json.load(handle)
    except Exception:
        stored = {}
    merged = defaultParams()
    for name, value in stored.items():
        if name in kParamSpec:
            merged[name] = value
    return merged


def saveParams(params):
    try:
        with open(kParamsFile, 'w', encoding='utf-8') as handle:
            json.dump(params, handle, indent=2)
    except Exception:
        pass


class ForbiddenOperation(Exception):
    pass


def forbid(name):
    reason = kForbiddenMethods.get(name, '不在面板允许的方法白名单里')
    raise ForbiddenOperation('%s：%s。面板端不提供这条路径，需要你本人在 CLI 或固件里操作。' % (name, reason))


class RobotSession:
    def __init__(self):
        self.lock = threading.RLock()
        self.device = None
        self.status = 'idle'
        self.errorMessage = ''
        self.serialNumber = ''
        self.anglesRaw = {n: 0.0 for n in kJointStatic}
        self.rawSeen = {n: False for n in kJointStatic}
        self.jointState = loadJointState()
        self.params = loadParams()
        self.enabled = {n: True for n in kJointStatic}
        self.enableStamp = {n: 0.0 for n in kJointStatic}
        self.enableRef = {n: 0.0 for n in kJointStatic}
        self.controlLoopHeld = False
        self.logLines = collections.deque(maxlen=300)
        self.blockedLines = collections.deque(maxlen=50)
        self.scanState = dict(running=False, index=0, total=0, laps=1, error='',
                              speed=0.0, period=0.0, elapsed=0.0, lagDeg=0.0, lagJoint=0,
                              channel=kScanChannelFirmware)
        self.scanStop = threading.Event()
        self.scanThread = None

    def log(self, text):
        self.logLines.append('%s  %s' % (time.strftime('%H:%M:%S'), text))

    def logBlocked(self, text):
        line = '%s  BLOCKED  %s' % (time.strftime('%H:%M:%S'), text)
        self.logLines.append(line)
        self.blockedLines.append(line)

    def jointOf(self, n):
        return getattr(self.device.robot, 'joint_%d' % n)

    def holdControlLoop(self):
        if self.device is None or self.controlLoopHeld:
            return
        self.device.robot.set_command_mode(kCommandModeHold)
        self.controlLoopHeld = True
        self.log('控制环转入待命：固件不再按 targetJoints 刷新六轴，机械臂交回面板单轴下发')

    def armControlLoop(self):
        if self.device is None:
            return
        self.device.robot.set_command_mode(kCommandModeTargetPoint)
        self.controlLoopHeld = False
        self.log('控制环交给固件：由 move_l 解出的 targetJoints 驱动六轴，单轴下发会先把它收回待命')

    def limitsOf(self, n):
        base = kJointDefaults[n]
        return base['lo'], base['hi']

    def displayDegOf(self, n, firmwareDeg):
        return firmwareDeg + self.jointState[n]['displayOffset']

    def revolutionsOf(self, n, displayDeg):
        static = kJointStatic[n]
        firmwareDeg = displayDeg - self.jointState[n]['displayOffset']
        signedDeg = -firmwareDeg if static['inverse'] else firmwareDeg
        return signedDeg / 360.0 * static['reduction']

    def firmwareJointOf(self, n, displayDeg):
        return displayDeg - self.jointState[n]['displayOffset'] + kFirmwareJointHome[n - 1]

    def firmwareSpeedOf(self, peakDegPerSec):
        return min(100.0, max(1.0, peakDegPerSec * kFirmwareJointSpeedPerDeg))

    def connectBlocking(self):
        with self.lock:
            if self.status == 'connected' and self.device is not None:
                return
            self.status = 'connecting'
            self.errorMessage = ''
        self.log('connecting usb ...')
        logger = fibre.Logger(verbose=False)
        try:
            dev = fibre.find_any(path='usb', timeout=kConnectTimeoutSeconds, logger=logger)
        except Exception as exc:
            with self.lock:
                self.status = 'error'
                self.errorMessage = '%s: %s' % (type(exc).__name__, exc)
            self.log('connect failed: %s' % self.errorMessage)
            return
        if dev is None:
            with self.lock:
                self.status = 'error'
                self.errorMessage = 'no device found'
            self.log('connect failed: no device found')
            return
        with self.lock:
            self.device = dev
            self.serialNumber = str(getattr(dev, 'serial_number', ''))
            self.status = 'connected'
            self.errorMessage = ''
            self.controlLoopHeld = False
        self.log('connected %s' % self.serialNumber)
        self.log('连接不写任何配置；温度需手动开启监测；零点写入需逐关节手动确认')
        self.refreshAngles()

    def dropConnection(self, reason):
        with self.lock:
            if self.status != 'connected':
                return
            self.status = 'error'
            self.errorMessage = reason
            self.device = None
        self.log('disconnected: %s' % reason)

    def refreshAngles(self):
        with self.lock:
            if self.device is None:
                return
            self.device.robot.joint_all.update_angle()
            time.sleep(kAngleSettleSeconds)
            now = time.time()
            for n in kJointStatic:
                value = float(self.jointOf(n).angle)
                if not self.enabled[n]:
                    if now - self.enableStamp[n] < kEnableQuietSeconds:
                        self.enableRef[n] = value
                    elif abs(value - self.enableRef[n]) > kManualMotionDeg:
                        self.enabled[n] = True
                        self.log('J%d 失能状态下角度变化 %.2f deg，判定为手动摆位，失能标记自动清除'
                                 % (n, value - self.enableRef[n]))
                self.anglesRaw[n] = value
                self.rawSeen[n] = True

    def serviceLoop(self):
        while True:
            if self.status in ('idle', 'error'):
                time.sleep(kReconnectDelaySeconds)
                try:
                    self.connectBlocking()
                except Exception:
                    pass
                continue
            if self.status == 'connecting':
                time.sleep(0.5)
                continue
            if self.scanBusy():
                time.sleep(kPollSeconds)
                continue
            try:
                self.refreshAngles()
            except Exception as exc:
                self.dropConnection('%s: %s' % (type(exc).__name__, exc))
                continue
            time.sleep(kPollSeconds)

    def snapshot(self):
        with self.lock:
            status = self.status
            errorMessage = self.errorMessage
            serial = self.serialNumber
            anglesRaw = dict(self.anglesRaw)
            rawSeen = dict(self.rawSeen)
            params = dict(self.params)
            enabled = dict(self.enabled)
            logLines = list(self.logLines)[-100:]
            blockedCount = len(self.blockedLines)
            jointState = {n: dict(entry) for n, entry in self.jointState.items()}
            scanState = dict(self.scanState)
        joints = []
        for n in sorted(kJointStatic):
            static = kJointStatic[n]
            state = jointState[n]
            lo, hi = self.limitsOf(n)
            homeDeg = kJointDefaults[n]['rest']
            displayDeg = (anglesRaw[n] + state['displayOffset']) if rawSeen[n] else None
            overDeg = 0.0
            if displayDeg is not None:
                if displayDeg < lo - kOverToleranceDeg:
                    overDeg = displayDeg - lo
                elif displayDeg > hi + kOverToleranceDeg:
                    overDeg = displayDeg - hi
            joints.append(dict(
                n=n, displayDeg=displayDeg, firmwareDeg=anglesRaw[n], lo=lo, hi=hi,
                homeDeg=homeDeg, overDeg=overDeg,
                inverse=static['inverse'], reduction=static['reduction'],
                displayOffset=state['displayOffset'], enabled=bool(enabled.get(n, True)),
            ))
        forbidden = [dict(name=name, reason=reason) for name, reason in kForbiddenMethods.items()]
        j3 = next(entry for entry in joints if entry['n'] == 3)
        j3Gap = self.j3GapDeg(j3['displayDeg']) if j3['displayDeg'] is not None else None
        return dict(status=status, errorMessage=errorMessage, serial=serial, joints=joints,
                    params=params, paramSpec=kParamSpec, log=logLines, forbidden=forbidden,
                    blockedCount=blockedCount, scan=scanState,
                    j3Gap=j3Gap, j4Clear=(j3Gap is not None and j3Gap >= kJ4GuardGapDeg),
                    j4GuardGap=kJ4GuardGapDeg,
                    j3GuardLimit=kJointDefaults[3]['rest'] - kJ4GuardGapDeg,
                    j4OpenDeg=kJointDefaults[3]['rest'] - kJ4GuardGapDeg - kHomeOpenMarginDeg,
                    serverTime=time.strftime('%H:%M:%S'))

    def j3GapDeg(self, j3Deg):
        return kJointDefaults[3]['rest'] - j3Deg

    def guardJ4Clearance(self, j3After):
        gap = self.j3GapDeg(j3After)
        if gap < kJ4GuardGapDeg:
            raise RuntimeError(
                'J4 此刻不能转：J3 只离开原点 %.1f°，上臂和下臂还贴在一起，'
                'J4 转动 ±10° 就会撞到下面的臂。'
                '先把 J3 打开到 %.0f° 以下（至少离原点 %.0f°）再转 J4。'
                % (gap, kJointDefaults[3]['rest'] - kJ4GuardGapDeg, kJ4GuardGapDeg))

    def moveJoints(self, targets, isRelative=False, skipReadback=False):
        results = []
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            self.holdControlLoop()
            plan = []
            for item in targets:
                n = int(item['joint'])
                if n not in kJointStatic:
                    raise RuntimeError('joint %s not found' % n)
                if isRelative:
                    target = self.displayDegOf(n, self.anglesRaw[n]) + float(item['deltaDeg'])
                else:
                    target = float(item['targetDeg'])
                lo, hi = self.limitsOf(n)
                if target < lo - 1e-6 or target > hi + 1e-6:
                    raise RuntimeError('J%d 目标 %.2f 超限 [%.1f, %.1f]' % (n, target, lo, hi))
                plan.append((n, target, float(item.get('degPerSec', kDefaultJointSpeedDeg))))
            if any(n == 4 and abs(target - self.displayDegOf(4, self.anglesRaw[4])) > kJ4MoveEpsilonDeg
                   for n, target, _ in plan):
                j3After = next((target for n, target, _ in plan if n == 3),
                               self.displayDegOf(3, self.anglesRaw[3]))
                self.guardJ4Clearance(j3After)
            j3Target = next((target for n, target, _ in plan if n == 3), None)
            if j3Target is not None and self.j3GapDeg(j3Target) < kJ4GuardGapDeg:
                j4Deg = self.displayDegOf(4, self.anglesRaw[4])
                if abs(j4Deg - kJointDefaults[4]['rest']) > kJ4MoveEpsilonDeg:
                    raise RuntimeError(
                        'J3 不能收到 %.2f deg：J4 现在 %.2f deg 不在原点，J3 收回去会直接压到它。'
                        '先把 J4 转回 %.0f deg，或者直接点「全部回零点」让面板按 让开 J3 -> J4 回零 -> 收 J3 的顺序走。'
                        % (j3Target, j4Deg, kJointDefaults[4]['rest']))
            for n, target, degPerSec in plan:
                motorSpeed = max(kMinMotorSpeed,
                                 min(kMaxMotorSpeed, degPerSec / 360.0 * kJointStatic[n]['reduction']))
                self.jointOf(n).set_position_with_time(self.revolutionsOf(n, target), motorSpeed)
                results.append('J%d -> %.2f deg (%.3f rev, %.2f rev/s)'
                               % (n, target, self.revolutionsOf(n, target), motorSpeed))
        for line in results:
            if not skipReadback:
                self.log(line)
        if skipReadback:
            return results
        time.sleep(0.15)
        self.refreshAngles()
        return results

    def scanBusy(self):
        return bool(self.scanState['running'])

    def rejectBusy(self, label):
        if self.scanBusy():
            raise RuntimeError('定点扫描正在跑（%d/%d 点），先点「停止」再%s'
                               % (self.scanState['index'], self.scanState['total'], label))

    def startScan(self, points, periodSec, speedDeg, laps=1, channel=kScanChannelFirmware):
        with self.lock:
            if self.status != 'connected' or self.device is None:
                raise RuntimeError('device not connected')
            missing = [n for n in sorted(kJointStatic) if not self.rawSeen[n]]
            if missing:
                raise RuntimeError('还没读到 %s 的角度，等一轮刷新再发'
                                   % ', '.join('J%d' % n for n in missing))
            self.rejectBusy('下发新轨迹')
            off = [n for n in sorted(kJointStatic) if not self.enabled.get(n, True)]
            if off:
                raise RuntimeError('%s 处于失能状态，六轴联动会拽着它们走。先全部使能。'
                                   % ','.join('J%d' % n for n in off))
            channel = kScanChannelPanel if channel == kScanChannelPanel else kScanChannelFirmware
            waypoints = self.scanWaypoints(points)
            periodSec = min(600.0, max(2.0, float(periodSec or 0)))
            speedDeg = min(kScanSpeedMaxDeg, max(kScanSpeedMinDeg, float(speedDeg or 0)))
            try:
                laps = int(float(laps or 1))
            except (TypeError, ValueError):
                raise RuntimeError('圈数不是数字')
            laps = min(kScanMaxLaps, max(1, laps))
            if laps > 1:
                wrap = max(abs(waypoints[0][k] - waypoints[-1][k]) for k in range(6))
                if wrap > kScanMaxStepDeg:
                    raise RuntimeError('轨迹首尾差 %.1f°（上限 %.1f°），不是闭环，跑不了多圈；'
                                       '把扫掠设成 360°' % (wrap, kScanMaxStepDeg))
            gap, gapJoint = self.scanStartGap(waypoints[0])
            if gap > kScanStartGapDeg:
                raise RuntimeError('起手点跟当前姿态差 %.1f°（J%d 差得最多，上限 %.0f°）：'
                                   '先点「移动到此位姿」走到扫描起点，别让第一帧就跨这么大'
                                   % (gap, gapJoint, kScanStartGapDeg))
            self.holdControlLoop()
            if channel == kScanChannelFirmware:
                self.alignFirmwareTarget(waypoints[0])
                self.armControlLoop()
            self.scanStop.clear()
            self.scanState.update(running=True, index=0, total=len(waypoints) * laps, laps=laps,
                                  error='', speed=speedDeg, period=periodSec, elapsed=0.0,
                                  lagDeg=0.0, lagJoint=0, channel=channel)
        self.log('扫描下发：%d 点 × %d 圈 / %.1f s每圈 / %.1f deg/s / %s 通道，起手点最大差 %.1f°'
                 % (len(waypoints), laps, periodSec, speedDeg,
                    '固件 200 Hz 补发' if channel == kScanChannelFirmware else '面板逐轴',
                    gap))
        self.scanThread = threading.Thread(target=self.scanLoop,
                                           args=(waypoints, periodSec, speedDeg, laps, channel),
                                           daemon=True)
        self.scanThread.start()

    def alignFirmwareTarget(self, targetDisplay):
        if self.device is None:
            return
        joints = [self.firmwareJointOf(n, targetDisplay[n - 1]) for n in range(1, 7)]
        current = [self.firmwareJointOf(n, self.displayDegOf(n, self.anglesRaw[n]))
                   for n in range(1, 7)]
        if max(abs(joints[k] - current[k]) for k in range(6)) < kFirmwareMinSpanDeg:
            joints[5] += kFirmwareMinSpanDeg
        self.device.robot.move_j(*joints)
        return self.scanState

    def scanWaypoints(self, points):
        if not isinstance(points, list) or not points:
            raise RuntimeError('没有轨迹点')
        if len(points) > kScanMaxPoints:
            raise RuntimeError('点数 %d 超过上限 %d' % (len(points), kScanMaxPoints))
        waypoints = []
        for index, item in enumerate(points):
            if not isinstance(item, (list, tuple)) or len(item) != 6:
                raise RuntimeError('第 %d 个点不是 6 个数' % (index + 1))
            try:
                row = [float(value) for value in item]
            except (TypeError, ValueError):
                raise RuntimeError('第 %d 个点里有非数字' % (index + 1))
            if not all(math.isfinite(value) for value in row):
                raise RuntimeError('第 %d 个点里有非数字' % (index + 1))
            for k, value in enumerate(row):
                lo, hi = self.limitsOf(k + 1)
                if value < lo - 1e-6 or value > hi + 1e-6:
                    raise RuntimeError('第 %d 点 J%d = %.2f 超出限位 [%.1f, %.1f]'
                                       % (index + 1, k + 1, value, lo, hi))
            if waypoints and max(abs(row[k] - waypoints[-1][k]) for k in range(6)) < kScanMinMoveDeg:
                continue
            waypoints.append(row)
        if len(waypoints) < 2:
            raise RuntimeError('有效轨迹点不足 2 个（相邻点几乎重合，没法插补）')
        for index in range(len(waypoints) - 1):
            step = max(abs(waypoints[index + 1][k] - waypoints[index][k]) for k in range(6))
            if step > kScanMaxStepDeg:
                raise RuntimeError('第 %d 点到第 %d 点跳了 %.1f°（单个关节上限 %.1f°），'
                                   '这条轨迹不连续，拒绝下发'
                                   % (index + 1, index + 2, step, kScanMaxStepDeg))
        return waypoints

    def scanStartGap(self, first):
        worst = 0.0
        worstJoint = 1
        for k in range(6):
            n = k + 1
            gap = abs(first[k] - self.displayDegOf(n, self.anglesRaw[n]))
            if gap > worst:
                worst = gap
                worstJoint = n
        return worst, worstJoint

    def scanLoop(self, waypoints, periodSec, speedDeg, laps=1, channel=kScanChannelFirmware):
        total = len(waypoints)
        ring = laps > 1
        frames = total * laps
        stepSec = periodSec / total
        useFirmware = channel == kScanChannelFirmware
        tickSec = 1.0 / (kScanHzFirmware if useFirmware else kScanHzDefault)
        startedAt = time.time()
        sent = 0
        tickIndex = 0
        sendCostTotal = 0.0
        sendCostWorst = 0.0
        sendTicks = 0
        sendOverRuns = 0
        error = ''
        lagWorst = 0.0
        lagJoint = 0
        rejectCount = 0
        command = [self.displayDegOf(n, self.anglesRaw[n]) for n in range(1, 7)]

        def commandJoint(n, value, seconds):
            deltaDeg = value - command[n - 1]
            revPerSec = abs(deltaDeg) / max(seconds, 1e-4) / 360.0 * kJointStatic[n]['reduction']
            motorSpeed = max(kScanMotorSpeedMin, min(kScanMotorSpeedMax, revPerSec))
            getattr(self.device.robot, 'joint_%d' % n).set_position_with_time(
                self.revolutionsOf(n, value), motorSpeed)
            command[n - 1] = value

        def commandFirmware(values):
            joints = [self.firmwareJointOf(n, values[n - 1]) for n in range(1, 7)]
            return bool(self.device.robot.move_j(*joints))

        if useFirmware:
            peakStep = 0.0
            for i in range(total):
                head = waypoints[i]
                tail = waypoints[(i + 1) % total] if ring else waypoints[min(i + 1, total - 1)]
                peakStep = max(peakStep, max(abs(tail[k] - head[k]) for k in range(6)))
            peakDegPerSec = peakStep / stepSec
            firmwareSpeed = self.firmwareSpeedOf(peakDegPerSec)
            try:
                self.device.robot.set_joint_speed(firmwareSpeed)
            except Exception as exc:
                self.log('固件速度设定失败（沿用上次值）：%s' % exc)

        try:
            while sent < frames:
                if self.scanStop.is_set():
                    break
                now = time.time()
                position = (now - startedAt) / stepSec
                if position >= frames:
                    break
                base = int(position)
                frac = position - base
                index = base % total
                head = waypoints[index]
                if ring:
                    tail = waypoints[(index + 1) % total]
                else:
                    tail = waypoints[min(index + 1, total - 1)]
                if self.device is None:
                    error = '设备掉线，扫描中断'
                    break
                sendStarted = time.time()
                values = [head[k] + (tail[k] - head[k]) * frac for k in range(6)]
                if useFirmware:
                    if max(abs(values[k] - command[k]) for k in range(6)) >= kScanDeadbandDeg:
                        if commandFirmware(values):
                            command[:] = values
                        else:
                            rejectCount += 1
                else:
                    for k in range(6):
                        if abs(values[k] - command[k]) < kScanDeadbandDeg:
                            continue
                        commandJoint(k + 1, values[k], tickSec)
                sendCost = time.time() - sendStarted
                sendCostTotal += sendCost
                sendTicks += 1
                if sendCost > sendCostWorst:
                    sendCostWorst = sendCost
                if sendCost > tickSec:
                    sendOverRuns += 1
                sent = base + 1
                with self.lock:
                    self.scanState['index'] = sent
                    self.scanState['elapsed'] = now - startedAt
                tickIndex += 1
                delay = startedAt + tickIndex * tickSec - time.time()
                time.sleep(delay if delay > 0 else 0.001)
            if not self.scanStop.is_set() and sent and self.device is not None:
                last = waypoints[0] if ring else waypoints[-1]
                if useFirmware:
                    if max(abs(last[k] - command[k]) for k in range(6)) >= kScanDeadbandDeg:
                        if commandFirmware(last):
                            command[:] = last
                else:
                    for k in range(6):
                        if abs(last[k] - command[k]) >= kScanDeadbandDeg:
                            commandJoint(k + 1, last[k], tickSec)
                try:
                    time.sleep(kScanTailSettleSec)
                    self.refreshAngles()
                    for k in range(6):
                        actual = self.displayDegOf(k + 1, self.anglesRaw[k + 1])
                        lag = abs(actual - command[k])
                        if lag > lagWorst:
                            lagWorst = lag
                            lagJoint = k + 1
                except Exception:
                    pass
        except Exception as exc:
            error = '%s: %s' % (type(exc).__name__, exc)
        finally:
            if useFirmware and self.device is not None:
                try:
                    self.device.robot.set_joint_speed(kFirmwareJointSpeedDefault)
                except Exception:
                    pass
                try:
                    self.holdControlLoop()
                except Exception as exc:
                    error = error or '收回控制环失败：%s' % exc
            stopped = self.scanStop.is_set()
            if stopped:
                try:
                    self.holdScanPose(speedDeg)
                except Exception as exc:
                    error = error or '停在当前位置失败：%s' % exc
            with self.lock:
                self.scanState.update(running=False, index=sent, error=error,
                                      elapsed=time.time() - startedAt,
                                      lagDeg=round(lagWorst, 3), lagJoint=lagJoint)
            if error:
                self.log('扫描中断：%s' % error)
            elif stopped:
                self.log('扫描已停止（%d/%d 帧），目标已锁在当前姿态' % (sent, frames))
            else:
                self.log('扫描跑完：%d 点 × %d 圈 / %.1f s / 最大跟随误差 %.2f° (J%d)'
                         % (total, laps, periodSec * laps, lagWorst, lagJoint))
            if useFirmware:
                self.log('固件通道：速度档 %.0f（峰值 %.1f deg/s），限位拒发 %d/%d 次'
                         % (firmwareSpeed, peakDegPerSec, rejectCount, sendTicks))
            if sendTicks:
                sendAvgMs = sendCostTotal / sendTicks * 1000.0
                self.log('USB 每帧 %.2f ms（最差 %.2f ms，超时 %d/%d 帧）：耗时算上限约 %.0f Hz'
                         % (sendAvgMs, sendCostWorst * 1000.0, sendOverRuns, sendTicks,
                            1000.0 / max(sendAvgMs, 0.1)))

    def holdScanPose(self, speedDeg):
        device = self.device
        if device is None:
            return
        device.robot.joint_all.update_angle()
        time.sleep(kAngleSettleSeconds)
        for n in sorted(kJointStatic):
            joint = getattr(device.robot, 'joint_%d' % n)
            displayDeg = self.displayDegOf(n, float(joint.angle))
            motorSpeed = max(kMinMotorSpeed,
                             min(kMaxMotorSpeed, speedDeg / 360.0 * kJointStatic[n]['reduction']))
            joint.set_position_with_time(self.revolutionsOf(n, displayDeg), motorSpeed)
        self.refreshAngles()

    def stopScan(self):
        if not self.scanBusy():
            return '没有正在跑的扫描'
        self.scanStop.set()
        return '已请求停止，当前点走完就锁住'

    def moveToPose(self, pose):
        missing = [key for key in ('x', 'y', 'z', 'a', 'b', 'c') if key not in pose]
        if missing:
            raise RuntimeError('movepose 需要 %s（XYZ 单位 mm，ABC 是欧拉角单位 deg，与固件 move_l 同序）'
                               % ', '.join(missing))
        x = float(pose['x'])
        y = float(pose['y'])
        z = float(pose['z'])
        a = float(pose['a'])
        b = float(pose['b'])
        c = float(pose['c'])
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            off = [n for n in sorted(kJointStatic) if not self.enabled.get(n, True)]
            if off:
                raise RuntimeError('%s 处于失能状态，六轴联动会带动它们。先全部使能再下发' %
                                   ','.join('J%d' % n for n in off))
            self.armControlLoop()
            ok = bool(self.device.robot.move_l(x, y, z, a, b, c))
            if ok:
                self.device.robot.set_enable(True)
        if not ok:
            raise RuntimeError('固件逆解失败：目标不可达，或 8 组解全部超出关节限位')
        self.log('move_l -> (%.1f, %.1f, %.1f) mm  rpy(%.1f, %.1f, %.1f)' % (x, y, z, a, b, c))
        time.sleep(0.15)
        self.refreshAngles()
        return 'goto (%.1f, %.1f, %.1f) mm' % (x, y, z)

    def driveJointTo(self, n, target):
        motorSpeed = max(kMinMotorSpeed,
                         min(kMaxMotorSpeed, kJointHomeSpeedDeg / 360.0 * kJointStatic[n]['reduction']))
        self.jointOf(n).set_position_with_time(self.revolutionsOf(n, target), motorSpeed)
        return 'J%d %.2f -> %.2f deg' % (n, self.displayDegOf(n, self.anglesRaw[n]), target)

    def restTargetOf(self, n):
        lo, hi = self.limitsOf(n)
        return max(lo, min(hi, kJointDefaults[n]['rest']))

    def waitJointDeg(self, n, target, speedDeg):
        timeout = (abs(self.displayDegOf(n, self.anglesRaw[n]) - target) / max(speedDeg, 1.0)
                   * kHomeWaitSlackRatio + kHomeWaitSeconds)
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.refreshAngles()
            if abs(self.displayDegOf(n, self.anglesRaw[n]) - target) <= kJointSettleToleranceDeg:
                return True
        return False

    def moveHome(self):
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            self.holdControlLoop()
            missing = [n for n in sorted(kJointStatic) if not self.rawSeen.get(n)]
            if missing:
                raise RuntimeError('还没读到 %s 的角度，先等一轮刷新'
                                   % ', '.join('J%d' % n for n in missing))
            skipped = [n for n in sorted(kJointStatic) if not self.enabled.get(n, True)]
            j3Moving = 3 not in skipped
            j4Moving = 4 not in skipped
            j4Deg = self.displayDegOf(4, self.anglesRaw[4])
            j4OffRest = abs(j4Deg - kJointDefaults[4]['rest']) > kJ4MoveEpsilonDeg
            if j4OffRest and not j4Moving and j3Moving:
                raise RuntimeError(
                    'J4 停在 %.2f deg（不在原点）且已失能：J3 一收回去就撞在它上面。'
                    '先给 J4 使能再点「全部回零点」，或者手动把 J4 摆回 %.0f deg。'
                    % (j4Deg, kJointDefaults[4]['rest']))
            j4Staged = j4OffRest and j4Moving and j3Moving
            moved = []
            for n in sorted(kJointStatic):
                if n in (3, 4) or n in skipped:
                    continue
                moved.append(self.driveJointTo(n, self.restTargetOf(n)))
            if j4Staged:
                j3Deg = self.displayDegOf(3, self.anglesRaw[3])
                if self.j3GapDeg(j3Deg) < kJ4GuardGapDeg:
                    openDeg = kJointDefaults[3]['rest'] - kJ4GuardGapDeg - kHomeOpenMarginDeg
                    moved.append(self.driveJointTo(3, openDeg))
                    self.log('回零点 1/3 · J3 先让开：%.2f -> %.2f deg（离原点 %.0f deg），'
                             '给 J4 腾出转动空间' % (j3Deg, openDeg, kJ4GuardGapDeg + kHomeOpenMarginDeg))
                    if not self.waitJointDeg(3, openDeg, kJointHomeSpeedDeg):
                        raise RuntimeError('J3 没开到 %.2f deg（现在 %.2f deg），已停住不再动，'
                                           'J4 也没有转，不会干涉。再点一次或手动把 J3 打开。'
                                           % (openDeg, self.displayDegOf(3, self.anglesRaw[3])))
                moved.append(self.driveJointTo(4, self.restTargetOf(4)))
                self.log('回零点 2/3 · J4 回零点：%.2f -> %.2f deg（J3 保持张开）'
                         % (j4Deg, self.restTargetOf(4)))
                if not self.waitJointDeg(4, self.restTargetOf(4), kJointHomeSpeedDeg):
                    raise RuntimeError('J4 停在 %.2f deg 没回到原点，J3 就停在 %.2f deg 不收回去，'
                                       '避免压到 J4。手动帮 J4 一把（或调大它的电流限幅）后再点一次「全部回零点」。'
                                       % (self.displayDegOf(4, self.anglesRaw[4]), self.displayDegOf(3, self.anglesRaw[3])))
                moved.append(self.driveJointTo(3, self.restTargetOf(3)))
                self.log('回零点 3/3 · J4 已到原点，J3 收回 %.2f deg' % self.restTargetOf(3))
                if not self.waitJointDeg(3, self.restTargetOf(3), kJointHomeSpeedDeg):
                    self.log('注意：J3 停在 %.2f deg，没收到 %.2f deg（多半是重力矩不够），'
                             '再点一次回零点或手动帮它一把'
                             % (self.displayDegOf(3, self.anglesRaw[3]), self.restTargetOf(3)))
            else:
                for n in (3, 4):
                    if n in skipped:
                        continue
                    moved.append(self.driveJointTo(n, self.restTargetOf(n)))
        self.log('全部回零点（%d 个关节，%.0f deg/s）: %s'
                 % (len(moved), kJointHomeSpeedDeg, '; '.join(moved)))
        if skipped:
            self.log('回零点跳过已失能关节: %s' % ', '.join('J%d' % n for n in skipped))
        return dict(moved=moved, skipped=skipped)

    def applyHomeOffset(self, joints):
        results = []
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            self.holdControlLoop()
            plan = []
            for n in joints:
                if n not in kJointStatic:
                    raise RuntimeError('joint %s not found' % n)
                plan.append((n, self.anglesRaw[n]))
            for n, _ in plan:
                self.jointOf(n).apply_home_offset()
            time.sleep(0.25)
            self.refreshAngles()
            for n, rawBefore in plan:
                rawAfter = self.anglesRaw[n]
                shift = (rawBefore - rawAfter + 180.0) % 360.0 - 180.0
                rest = kJointDefaults[n]['rest']
                self.jointState[n]['displayOffset'] = rest - rawAfter
                lo, hi = self.limitsOf(n)
                results.append('J%d 写零点：当前姿态记为基准 %.2f deg（固件读数 %.2f -> %.2f，编码器零点平移 %.2f），限位仍是 [%.1f, %.1f]'
                               % (n, rest, rawBefore, rawAfter, shift, lo, hi))
            saveJointState(self.jointState)
        for line in results:
            self.log(line)
        return results

    def clearDisplayOffset(self):
        with self.lock:
            self.jointState = defaultJointState()
            saveJointState(self.jointState)
        self.log('面板显示偏移已清零（只改面板，没碰设备）；此刻显示的就是固件原始读数')
        self.refreshAngles()

    def setRgb(self, enabled, mode):
        mode = int(mode)
        if mode < kRgbModeMin or mode > kRgbModeMax:
            raise RuntimeError('RGB 模式只有 %d~%d（彩虹/呼吸/闪烁/全红/全绿/全蓝），固件里没有 %d 这一档'
                               % (kRgbModeMin, kRgbModeMax, mode))
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            self.device.robot.set_rgb_enable(bool(enabled))
            self.device.robot.set_rgb_mode(mode)
        self.log('RGB enabled=%s mode=%d' % (enabled, mode))
        return 'RGB %s · 模式 %d' % ('开' if enabled else '关', mode)

    def setEnable(self, joints, enabled):
        targets = sorted(joints) if joints else sorted(kJointStatic)
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            self.holdControlLoop()
            for n in targets:
                if n not in kJointStatic:
                    raise RuntimeError('joint %s not found' % n)
                self.jointOf(n).set_enable(bool(enabled))
                self.enabled[n] = bool(enabled)
                self.enableStamp[n] = time.time()
                self.enableRef[n] = self.anglesRaw[n]
        label = 'J' + ',J'.join(str(n) for n in targets) if len(targets) < len(kJointStatic) else '全部关节'
        self.log('%s enabled=%s' % (label, enabled))
        time.sleep(0.2)
        self.refreshAngles()
        return label

    def setParam(self, joints, name, value):
        for candidate in (name, 'set_' + name):
            if candidate in kForbiddenMethods:
                self.logBlocked('param write rejected: %s' % candidate)
                forbid(candidate)
        if name not in kParamSpec:
            self.logBlocked('param write rejected: unknown %r' % name)
            raise RuntimeError('参数 %r 不在白名单里，面板不允许写' % name)
        spec = kParamSpec[name]
        if spec['kind'] == 'bool':
            value = bool(value)
        elif spec['kind'] == 'int':
            value = int(value)
        else:
            value = float(value)
        if spec['kind'] != 'bool':
            if value < spec['min'] or value > spec['max']:
                raise RuntimeError('%s = %s 超出允许区间 [%s, %s]'
                                   % (name, value, spec['min'], spec['max']))
        with self.lock:
            if self.status != 'connected':
                raise RuntimeError('device not connected')
            for n in joints:
                if n not in kJointStatic:
                    raise RuntimeError('joint %s not found' % n)
                getattr(self.jointOf(n), 'set_' + name)(value)
            self.params[name] = value
            saveParams(self.params)
        self.log('param %s=%s on %s (EEPROM)' % (name, value, joints))

    def rejectDangerous(self, label):
        self.logBlocked('endpoint rejected: %s' % label)
        forbid(label)


session = RobotSession()


class Handler(BaseHTTPRequestHandler):
    server_version = 'dummy-panel/1.2'

    def log_message(self, fmt, *args):
        pass

    def sendJson(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def sendFile(self, path, contentType):
        try:
            with open(path, 'rb') as handle:
                body = handle.read()
        except OSError:
            self.sendJson(dict(ok=False, error='file not found'), 404)
            return
        self.send_response(200)
        self.send_header('Content-Type', contentType)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def sendUrdfAsset(self, relative):
        root = os.path.realpath(os.path.join(kHomeDir, 'urdf'))
        target = os.path.realpath(os.path.join(root, relative))
        if not target.startswith(root + os.sep):
            self.sendJson(dict(ok=False, error='forbidden'), 403)
            return
        lower = target.lower()
        if lower.endswith('.urdf'):
            self.sendFile(target, 'application/xml; charset=utf-8')
        elif lower.endswith('.stl'):
            self.sendFile(target, 'application/octet-stream')
        else:
            self.sendJson(dict(ok=False, error='unsupported asset'), 415)

    def do_GET(self):
        path = self.path.split('?')[0].rstrip('/') or '/'
        if path in ('/', '/index.html'):
            self.sendFile(os.path.join(kHomeDir, 'index.html'), 'text/html; charset=utf-8')
            return
        if path.startswith('/api/state'):
            self.sendJson(dict(ok=True, **session.snapshot()))
            return
        if path == '/three.min.js':
            self.sendFile(os.path.join(kHomeDir, 'three.min.js'), 'application/javascript; charset=utf-8')
            return
        if path == '/model.bin':
            self.sendFile(os.path.join(kHomeDir, 'panel_model.bin'), 'application/octet-stream')
            return
        if path.startswith('/urdf/'):
            self.sendUrdfAsset(path[len('/urdf/'):])
            return
        self.sendJson(dict(ok=False, error='not found'), 404)

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b'{}'
        try:
            payload = json.loads(body.decode('utf-8')) if body else {}
        except Exception:
            self.sendJson(dict(ok=False, error='bad json'), 400)
            return
        path = self.path.split('?')[0].rstrip('/')
        try:
            if path in kScanBlockedPaths and session.scanBusy():
                session.rejectBusy('做别的动作')
            if path in kDecoyPaths:
                session.rejectDangerous(kDecoyPaths[path])
            elif path == '/api/scanrun':
                session.startScan(payload.get('points', []),
                                  payload.get('periodSec', 0),
                                  payload.get('speedDegPerSec', 0),
                                  payload.get('laps', 1),
                                  payload.get('channel', kScanChannelFirmware))
                self.sendJson(dict(ok=True, **session.snapshot()))
                return
            elif path == '/api/scanstop':
                message = session.stopScan()
                self.sendJson(dict(ok=True, message=message, **session.snapshot()))
                return
            elif path == '/api/applyhomeoffset':
                session.applyHomeOffset([int(x) for x in payload.get('joints', [])])
            elif path == '/api/movehome':
                outcome = session.moveHome()
                self.sendJson(dict(ok=True, moved=outcome['moved'], skipped=outcome['skipped'],
                                   message='; '.join(outcome['moved']),
                                   **session.snapshot()))
                return
            elif path == '/api/cleardisplayoffset':
                session.clearDisplayOffset()
            elif path == '/api/movejoints':
                skipReadback = bool(payload.get('skipReadback'))
                session.moveJoints(payload.get('targets', []), skipReadback=skipReadback)
                if skipReadback:
                    self.sendJson(dict(ok=True))
                    return
            elif path == '/api/movepose':
                message = session.moveToPose(payload)
                self.sendJson(dict(ok=True, message=message, **session.snapshot()))
                return
            elif path == '/api/setrgb':
                message = session.setRgb(payload.get('enabled', True), payload.get('mode', kRgbModeMin))
                self.sendJson(dict(ok=True, message=message, **session.snapshot()))
                return
            elif path == '/api/jog':
                session.moveJoints(payload.get('targets', []), isRelative=True)
            elif path == '/api/setenable':
                label = session.setEnable([int(x) for x in payload.get('joints', [])],
                                          bool(payload.get('enabled')))
                self.sendJson(dict(ok=True, label=label, **session.snapshot()))
                return
            elif path == '/api/setparam':
                session.setParam([int(x) for x in payload.get('joints', [])],
                                 payload.get('name', ''), payload.get('value'))
            elif path == '/api/reconnect':
                session.dropConnection('manual reconnect')
            elif path == '/api/clearlog':
                session.logLines.clear()
            else:
                self.sendJson(dict(ok=False, error='not found'), 404)
                return
        except ForbiddenOperation as exc:
            self.sendJson(dict(ok=False, error=str(exc), blocked=True), 403)
            return
        except Exception as exc:
            session.log('error: %s' % exc)
            self.sendJson(dict(ok=False, error='%s' % exc), 400)
            return
        self.sendJson(dict(ok=True, **session.snapshot()))


def main():
    session.log('panel up · allowed: state / movejoints / jog / movepose / movehome / applyhomeoffset / '
                'setenable / setparam / setrgb / scanrun / scanstop')
    session.log('red line · never implemented: do_calibration, calibrate_home_offset, erase_configs, '
                'reboot, set_node_id')

    def shutdown(signum, _frame):
        session.log('收到退出信号 %d：停扫描、等 USB 事务收尾再退，避免端口卡死' % signum)
        session.scanStop.set()
        thread = session.scanThread
        if thread is not None and thread.is_alive():
            thread.join(3.0)
        time.sleep(0.6)
        os._exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    threading.Thread(target=session.serviceLoop, daemon=True).start()
    server = ThreadingHTTPServer((kBindHost, kPort), Handler)
    session.log('panel listening on http://%s:%d' % (kBindHost, kPort))
    print('dummy-panel listening on %s:%d' % (kBindHost, kPort), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
