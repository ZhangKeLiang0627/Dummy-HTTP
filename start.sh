#!/bin/sh
# 后台启动面板，Ubuntu / macOS 通用。
#
# 用法：
#   ./start.sh                                    # 用 PATH 里的 python3
#   PYTHON=/opt/conda/bin/python3 ./start.sh      # 换解释器（Mac 上指到 conda 环境）
#   PORT=8770 LOG=panel.log ./start.sh            # 覆盖端口 / 日志
#   ./start.sh stop                               # 只停不启
#
# 跟原来那版的区别：不再依赖 setsid（macOS 没有这个命令），统一用 nohup + 后台作业，
# 两个平台行为一致。PID 记在 .panel.pid，重复执行会先停旧的再起新的。

set -u

cd "$(dirname "$0")" || exit 1

PYTHON=${PYTHON:-python3}
LOG=${LOG:-panel.log}
PIDFILE=${PIDFILE:-.panel.pid}
PORT=${PORT:-8770}

# 进程还在不在
alive() {
    [ -n "${1:-}" ] && kill -0 "$1" 2>/dev/null
}

# 端口上现在是谁，没有 lsof 就算了
port_pid() {
    command -v lsof >/dev/null 2>&1 || return 0
    lsof -ti "tcp:$PORT" 2>/dev/null | head -1
}

# 确认这个 pid 确实是我们的 server.py，防 pid 复用误杀
own_process() {
    [ "$(port_pid)" = "$1" ] && return 0
    cmd=$(ps -p "$1" -o command= 2>/dev/null) || return 1
    case "$cmd" in
        *server.py*) return 0 ;;
    esac
    return 1
}

# 等它自己退出，最多 3 秒，还不走就强杀
wait_gone() {
    pid=$1
    i=0
    while alive "$pid" && [ "$i" -lt 30 ]; do
        sleep 0.1
        i=$((i + 1))
    done
    if alive "$pid"; then
        kill -9 "$pid" 2>/dev/null
        sleep 0.3
    fi
}

stop_panel() {
    stopped=0
    pid=""

    if [ -f "$PIDFILE" ]; then
        pid=$(cat "$PIDFILE" 2>/dev/null)
        if alive "${pid:-}" && own_process "${pid:-}"; then
            kill "$pid" 2>/dev/null && stopped=1
            wait_gone "$pid"
        fi
        rm -f "$PIDFILE"
    fi

    # 兜底：pidfile 丢了或内容过期，但端口还被占着
    other=$(port_pid)
    if [ -n "${other:-}" ] && [ "$other" != "${pid:-}" ]; then
        echo "端口 ${PORT} 被 pid=${other} 占着，一并停掉"
        kill "$other" 2>/dev/null
        wait_gone "$other"
        stopped=1
    fi

    [ "$stopped" = 1 ] && echo "已停止旧实例"
    return 0
}

start_panel() {
    command -v "$PYTHON" >/dev/null 2>&1 || {
        echo "找不到解释器 ${PYTHON}，用 PYTHON=/path/to/python 指定一个"
        exit 1
    }

    : > "$LOG" 2>/dev/null

    # nohup 负责「终端关掉也不退出」，这原本是 setsid 干的活，但它 macOS 上没有；
    # </dev/null 断开 stdin，避免后台进程挂在终端上。
    nohup "$PYTHON" -u server.py >>"$LOG" 2>&1 </dev/null &
    pid=$!
    echo "$pid" > "$PIDFILE"

    sleep 2
    if ! alive "$pid"; then
        echo "启动失败，pid=${pid} 已经退出了。${LOG} 最后几行："
        tail -n 15 "$LOG" 2>/dev/null
        rm -f "$PIDFILE"
        exit 1
    fi

    echo "已启动 pid=${pid}，日志 ${LOG}"

    if command -v curl >/dev/null 2>&1; then
        code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" 2>/dev/null)
        if [ "$code" = "200" ]; then
            echo "自检 HTTP 200，面板 http://127.0.0.1:${PORT}"
        else
            echo "自检 HTTP ${code}（可能还在初始化，稍后看 ${LOG}）"
        fi
    else
        echo "面板 http://127.0.0.1:${PORT}"
    fi
}

case "${1:-}" in
    stop|--stop) stop_panel ;;
    start|"") stop_panel; start_panel ;;
    *)
        echo "用法: ${0} [start|stop]"
        exit 2
        ;;
esac
