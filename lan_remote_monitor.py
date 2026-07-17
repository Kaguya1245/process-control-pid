"""
单文件局域网工控远程监控程序

依赖安装：
    pip install fastapi uvicorn

随现有 Qt 工程启动：
    python main.py

单独仿真运行：
    python lan_remote_monitor.py

手机热点访问步骤：
    1. 手机开启个人热点。
    2. 电脑连接该手机热点。
    3. 运行 python main.py。
    4. 查看控制台打印的“手机访问地址”，在手机浏览器输入 http://电脑局域网IP:端口。

可选配置：
    PowerShell 设置端口：
        $env:LAN_MONITOR_PORT="8000"
    PowerShell 设置参数修改密码：
        $env:LAN_MONITOR_PASSWORD="123456"

说明：
    - Web 服务监听 0.0.0.0，只用于局域网访问，不需要公网或内网穿透。
    - FastAPI/uvicorn 在后台线程运行，Qt 控制循环和 PLC/仿真采集不被阻塞。
    - 参数修改通过 Qt 信号回到主线程执行，避免 Web 线程直接操作控制对象。
    - 前端 HTML、CSS、JS 和轻量 ECharts 兼容绘图实现全部内嵌，断开公网后仍可在热点局域网加载。
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any


DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8000
MODIFY_INTERVAL_S = 0.8


@dataclass
class RemoteMonitorConfig:
    """远程监控服务配置。"""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    password: str = ""
    modify_interval_s: float = MODIFY_INTERVAL_S


class RealtimeCache:
    """线程安全实时数据缓存，Web 接口只读缓存，避免阻塞控制循环。"""

    def __init__(self, service: Any, settings: Any) -> None:
        self.service = service
        self.settings = settings
        self._lock = threading.RLock()
        self._payload: dict[str, Any] | None = None
        self._last_error: float | None = None
        self._last_ts: datetime | None = None

    def update_snapshot(self, snapshot: Any) -> None:
        """由 Qt 主线程的 snapshot_changed 信号调用，刷新 Web 侧缓存。"""

        with self._lock:
            params = self.service.params
            error = float(snapshot.sp) - float(snapshot.pv)
            derivative = 0.0
            if self._last_error is not None and self._last_ts is not None:
                dt = max((snapshot.timestamp - self._last_ts).total_seconds(), 1e-6)
                derivative = float(params.kd) * (error - self._last_error) / dt
            proportional = float(params.kp) * error
            pid_state = getattr(getattr(self.service, "pid", None), "state", None)
            integral = float(getattr(pid_state, "integral", 0.0) or 0.0)
            flow_low, flow_high = self.settings.range.flow_l_min
            level_low, level_high = self.settings.range.level_cm
            pv_low = float(self.settings.alarm.pv_low)
            pv_high = float(self.settings.alarm.pv_high)
            output_min = float(params.output_min)
            output_max = float(params.output_max)

            self._payload = {
                "ok": True,
                "timestamp": snapshot.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "data": {
                    "pv": round(float(snapshot.pv), 4),
                    "sp": round(float(snapshot.sp), 4),
                    "valve_out": round(float(snapshot.out), 4),
                    "valve_set": round(float(getattr(self.service, "manual_output", snapshot.out)), 4),
                    "flow_raw_ma": round(float(getattr(snapshot, "flow_raw_ma", 4.0)), 4),
                    "level": round(float(getattr(snapshot, "level", 0.0)), 4),
                    "level_raw_ma": round(float(getattr(snapshot, "level_raw_ma", 4.0)), 4),
                    "mode": getattr(snapshot.mode, "value", str(snapshot.mode)),
                    "connected": bool(snapshot.connected),
                    "running": bool(self.service.is_running()),
                    "message": str(getattr(snapshot, "message", "")),
                    "pid": {
                        "kp": round(float(params.kp), 6),
                        "ki": round(float(params.ki), 6),
                        "kd": round(float(params.kd), 6),
                        "p_term": round(proportional, 6),
                        "i_term": round(integral, 6),
                        "d_term": round(derivative, 6),
                        "sample_time_s": round(float(params.sample_time_s), 6),
                        "integral_separation_threshold": round(float(params.integral_separation_threshold), 6),
                        "output_min": round(output_min, 6),
                        "output_max": round(output_max, 6),
                    },
                    "limits": {
                        "flow_low": round(float(flow_low), 6),
                        "flow_high": round(float(flow_high), 6),
                        "level_low": round(float(level_low), 6),
                        "level_high": round(float(level_high), 6),
                        "valve_low": 0.0,
                        "valve_high": 100.0,
                        "pid_low": 0.0,
                        "pid_high": 999.0,
                        "sp_low": round(float(flow_low), 6),
                        "sp_high": round(float(flow_high), 6),
                    },
                    "alarm": {
                        "pv_low": pv_low,
                        "pv_high": pv_high,
                        "pv_alarm": float(snapshot.pv) < pv_low or float(snapshot.pv) > pv_high,
                        "valve_alarm": float(snapshot.out) < output_min or float(snapshot.out) > output_max,
                    },
                    "device": {
                        "mode": str(self.settings.device.mode),
                        "plc_ip": str(self.settings.device.plc_ip),
                    },
                },
            }
            self._last_error = error
            self._last_ts = snapshot.timestamp

    def get_payload(self, password_enabled: bool) -> dict[str, Any]:
        """返回实时数据；若控制循环尚未产生快照，则返回当前配置的安全默认值。"""

        with self._lock:
            if self._payload is not None:
                payload = dict(self._payload)
                payload["password_enabled"] = password_enabled
                return payload

        params = self.service.params
        flow_low, flow_high = self.settings.range.flow_l_min
        return {
            "ok": True,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "password_enabled": password_enabled,
            "data": {
                "pv": float(getattr(self.service, "last_pv", 0.0)),
                "sp": float(getattr(self.service, "sp", self.settings.pid.setpoint)),
                "valve_out": float(getattr(self.service, "last_out", self.settings.pid.manual_output)),
                "valve_set": float(getattr(self.service, "manual_output", self.settings.pid.manual_output)),
                "flow_raw_ma": float(getattr(self.service, "last_flow_raw_ma", 4.0)),
                "level": float(getattr(self.service, "last_level", 0.0)),
                "level_raw_ma": float(getattr(self.service, "last_level_raw_ma", 4.0)),
                "mode": str(getattr(getattr(self.service, "mode", ""), "value", "manual")),
                "connected": bool(self.service.client.is_connected()),
                "running": bool(self.service.is_running()),
                "message": "等待实时采样",
                "pid": {
                    "kp": float(params.kp),
                    "ki": float(params.ki),
                    "kd": float(params.kd),
                    "p_term": 0.0,
                    "i_term": float(getattr(getattr(getattr(self.service, "pid", None), "state", None), "integral", 0.0) or 0.0),
                    "d_term": 0.0,
                    "sample_time_s": float(params.sample_time_s),
                    "integral_separation_threshold": float(params.integral_separation_threshold),
                    "output_min": float(params.output_min),
                    "output_max": float(params.output_max),
                },
                "limits": {
                    "flow_low": float(flow_low),
                    "flow_high": float(flow_high),
                    "level_low": float(self.settings.range.level_cm[0]),
                    "level_high": float(self.settings.range.level_cm[1]),
                    "valve_low": 0.0,
                    "valve_high": 100.0,
                    "pid_low": 0.0,
                    "pid_high": 999.0,
                    "sp_low": float(flow_low),
                    "sp_high": float(flow_high),
                },
                "alarm": {
                    "pv_low": float(self.settings.alarm.pv_low),
                    "pv_high": float(self.settings.alarm.pv_high),
                    "pv_alarm": False,
                    "valve_alarm": False,
                },
                "device": {
                    "mode": str(self.settings.device.mode),
                    "plc_ip": str(self.settings.device.plc_ip),
                },
            },
        }


def _safe_float(raw: Any, name: str) -> float:
    """把前端输入转换为 float，并给出明确错误信息。"""

    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数字") from exc
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{name} 不能为 NaN 或无穷大")
    return value


def _clamp_or_error(value: float, low: float, high: float, name: str) -> float:
    """边界校验：超限直接拒绝，避免误下发。"""

    if low > high:
        low, high = high, low
    if value < low or value > high:
        raise ValueError(f"{name} 超出允许范围 [{low}, {high}]")
    return value


class _RateLimiter:
    """按客户端 IP 做简单限流，避免手机误触导致频繁下发。"""

    def __init__(self, interval_s: float) -> None:
        self.interval_s = interval_s
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}

    def check(self, client_ip: str) -> tuple[bool, float]:
        now = time.monotonic()
        with self._lock:
            last = self._last.get(client_ip, 0.0)
            wait = self.interval_s - (now - last)
            if wait > 0:
                return False, wait
            self._last[client_ip] = now
            return True, 0.0


class _QtParamDispatcher:
    """通过 Qt 信号把 Web 参数修改请求派发到 Qt 主线程。"""

    def __init__(self, service: Any) -> None:
        from app.models import ControlMode, PidParams
        from app.qt_compat import QObject, Signal, Slot

        class Dispatcher(QObject):
            request = Signal(object)

            def __init__(self, outer_service: Any) -> None:
                super().__init__()
                self.service = outer_service
                self.request.connect(self._apply)

            @Slot(object)
            def _apply(self, task: dict[str, Any]) -> None:
                result = task["result"]
                done = task["done"]
                changes = task["changes"]
                try:
                    params = self.service.params
                    if "sp" in changes:
                        self.service.set_setpoint(float(changes["sp"]))
                    if "valve_set" in changes:
                        self.service.set_mode(ControlMode.MANUAL)
                        self.service.set_manual_output(float(changes["valve_set"]))
                    if any(key in changes for key in ("kp", "ki", "kd")):
                        new_params = PidParams(
                            kp=float(changes.get("kp", params.kp)),
                            ki=float(changes.get("ki", params.ki)),
                            kd=float(changes.get("kd", params.kd)),
                            sample_time_s=float(params.sample_time_s),
                            integral_separation_threshold=float(params.integral_separation_threshold),
                            output_min=float(params.output_min),
                            output_max=float(params.output_max),
                        )
                        self.service.set_pid_params(new_params)
                    result["ok"] = True
                    result["message"] = "参数修改成功"
                except Exception as exc:
                    result["ok"] = False
                    result["message"] = f"参数修改失败：{exc}"
                finally:
                    done.set()

        self._dispatcher = Dispatcher(service)

    def submit(self, changes: dict[str, float], timeout_s: float = 3.0) -> dict[str, Any]:
        """同步等待 Qt 主线程完成参数应用，超时则返回失败。"""

        done = threading.Event()
        result: dict[str, Any] = {}
        self._dispatcher.request.emit({"changes": changes, "done": done, "result": result})
        if not done.wait(timeout_s):
            return {"ok": False, "message": "参数修改超时，控制线程未响应"}
        return result


class LanRemoteMonitor:
    """FastAPI 后台服务包装器。"""

    def __init__(self, service: Any, settings: Any, config: RemoteMonitorConfig) -> None:
        self.service = service
        self.settings = settings
        self.config = config
        self.cache = RealtimeCache(service, settings)
        self.dispatcher = _QtParamDispatcher(service)
        self.rate_limiter = _RateLimiter(config.modify_interval_s)
        self.server: Any | None = None
        self.thread: threading.Thread | None = None
        self._connect_qt_signals()

    def _connect_qt_signals(self) -> None:
        """连接控制服务信号，实时更新 Web 缓存。"""

        try:
            self.service.snapshot_changed.connect(self.cache.update_snapshot)
        except Exception as exc:
            print(f"[LAN监控] 连接实时数据缓存失败：{exc}")

    def start(self) -> None:
        """启动 uvicorn 后台线程。"""

        try:
            import uvicorn
        except Exception:
            print("[LAN监控] 未安装 uvicorn，无法启动 Web 服务。请执行：pip install fastapi uvicorn")
            return

        app = self._build_app()
        port = _select_available_port(self.config.port)
        self.config.port = port
        self._print_access_urls(port)
        uvicorn_config = uvicorn.Config(
            app,
            host=self.config.host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        self.server = uvicorn.Server(uvicorn_config)
        self.thread = threading.Thread(target=self.server.run, name="LAN-Remote-Monitor", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """通知 uvicorn 退出，主程序关闭时调用。"""

        if self.server is not None:
            self.server.should_exit = True

    def _print_access_urls(self, port: int) -> None:
        ips = _get_lan_ips()
        print("\n================ 局域网远程监控已启动 ================")
        print(f"[LAN监控] 监听地址：0.0.0.0:{port}")
        if self.config.password:
            print("[LAN监控] 参数修改已启用密码保护。")
        else:
            print("[LAN监控] 参数修改未设置密码；仅建议在可信局域网使用。")
        if ips:
            print(f"[LAN监控] 手机优先访问：http://{ips[0]}:{port}")
        for ip in ips[1:]:
            print(f"[LAN监控] 其它可尝试地址：http://{ip}:{port}")
        print(f"[LAN监控] 电脑本机测试：http://127.0.0.1:{port}")
        print("[LAN监控] 如果手机打不开，请确认电脑和手机处于同一热点/局域网，并允许防火墙放行 Python。")
        print("======================================================\n")

    def _build_app(self) -> Any:
        """构建 FastAPI 应用。FastAPI 延迟导入，避免依赖缺失影响 Qt 主程序。"""

        try:
            from fastapi import FastAPI, Request
            from fastapi.responses import HTMLResponse, JSONResponse, Response
        except Exception as exc:
            raise RuntimeError("未安装 FastAPI，请执行：pip install fastapi uvicorn") from exc
        globals().update(
            {
                "Request": Request,
                "HTMLResponse": HTMLResponse,
                "JSONResponse": JSONResponse,
                "Response": Response,
            }
        )

        app = FastAPI(title="局域网工控远程监控", version="1.0")

        @app.middleware("http")
        async def access_log(request: Request, call_next):  # type: ignore[no-untyped-def]
            start = time.monotonic()
            client = request.client.host if request.client else "unknown"
            try:
                response = await call_next(request)
                status = response.status_code
                return response
            except Exception as exc:
                status = 500
                print(f"[LAN访问] {client} {request.method} {request.url.path} -> 500，异常：{exc}")
                return JSONResponse({"ok": False, "message": f"服务器异常：{exc}"}, status_code=500)
            finally:
                elapsed_ms = (time.monotonic() - start) * 1000
                print(f"[LAN访问] {client} {request.method} {request.url.path} -> {status} ({elapsed_ms:.1f} ms)")

        @app.get("/", response_class=HTMLResponse)
        async def index() -> HTMLResponse:
            return HTMLResponse(HTML_PAGE)

        @app.get("/favicon.ico")
        async def favicon() -> Response:
            return Response(status_code=204)

        @app.get("/api/realtime")
        async def realtime() -> JSONResponse:
            try:
                snapshot = self.service.latest_snapshot()
                if snapshot is not None:
                    self.cache.update_snapshot(snapshot)
                payload = self.cache.get_payload(password_enabled=bool(self.config.password))
                return JSONResponse(payload)
            except Exception as exc:
                print(f"[LAN监控] 读取实时数据失败：{exc}")
                return JSONResponse({"ok": False, "message": f"读取实时数据失败：{exc}"}, status_code=500)

        @app.post("/api/modify_param")
        async def modify_param(request: Request) -> JSONResponse:
            client = request.client.host if request.client else "unknown"
            try:
                allowed, wait = self.rate_limiter.check(client)
                if not allowed:
                    return JSONResponse(
                        {"ok": False, "message": f"提交过于频繁，请 {wait:.1f}s 后再试"},
                        status_code=429,
                    )

                body = await request.json()
                if self.config.password and str(body.get("password", "")) != self.config.password:
                    print(f"[LAN修改] {client} 密码错误，拒绝参数修改。")
                    return JSONResponse({"ok": False, "message": "密码错误，参数未下发"}, status_code=403)

                changes = self._validate_changes(body)
                if not changes:
                    return JSONResponse({"ok": False, "message": "没有需要修改的参数"}, status_code=400)

                print(f"[LAN修改] {client} 请求修改参数：{changes}")
                result = self.dispatcher.submit(changes)
                print(f"[LAN修改] {client} 修改结果：{result}")
                status_code = 200 if result.get("ok") else 500
                return JSONResponse(result, status_code=status_code)
            except ValueError as exc:
                print(f"[LAN修改] {client} 参数校验失败：{exc}")
                return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
            except Exception as exc:
                print(f"[LAN修改] {client} 参数修改异常：{exc}")
                return JSONResponse({"ok": False, "message": f"参数修改异常：{exc}"}, status_code=500)

        return app

    def _validate_changes(self, body: dict[str, Any]) -> dict[str, float]:
        """校验并提取允许下发的参数。"""

        data = body.get("params", body)
        if not isinstance(data, dict):
            raise ValueError("请求体格式错误，应为 JSON 对象")

        changes: dict[str, float] = {}
        flow_low, flow_high = self.settings.range.flow_l_min
        validators = {
            "valve_set": (0.0, 100.0, "阀门设定开度"),
            "sp": (float(flow_low), float(flow_high), "流量设定值 SP"),
            "kp": (0.0, 999.0, "Kp"),
            "ki": (0.0, 999.0, "Ki"),
            "kd": (0.0, 999.0, "Kd"),
        }
        for key, (low, high, name) in validators.items():
            if key not in data or data[key] in (None, ""):
                continue
            value = _safe_float(data[key], name)
            changes[key] = _clamp_or_error(value, low, high, name)
        return changes


def _port_available(port: int) -> bool:
    """检查端口是否可绑定。"""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("", int(port)))
            return True
        except OSError:
            return False


def _select_available_port(start_port: int) -> int:
    """默认端口被占用时自动顺延，避免主程序启动失败。"""

    port = int(start_port)
    for candidate in range(port, port + 20):
        if _port_available(candidate):
            if candidate != port:
                print(f"[LAN监控] 端口 {port} 已被占用，自动改用 {candidate}。")
            return candidate
    return port


def _get_lan_ips() -> list[str]:
    """获取电脑当前可用于手机访问的局域网 IPv4 地址。"""

    primary = _get_primary_lan_ip()
    ips: list[str] = []
    seen: set[str] = set()
    if primary:
        ips.append(primary)
        seen.add(primary)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.168.255.255", 1))
            ip = sock.getsockname()[0]
            if _is_lan_ip(ip) and ip not in seen:
                ips.append(ip)
                seen.add(ip)
    except Exception:
        pass
    try:
        host = socket.gethostname()
        for item in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = item[4][0]
            if _is_lan_ip(ip) and ip not in seen:
                ips.append(ip)
                seen.add(ip)
    except Exception:
        pass
    if not ips:
        ips.append("127.0.0.1")
    return ips


def _get_primary_lan_ip() -> str | None:
    """获取默认路由使用的 IPv4，一般就是连接手机热点的 WLAN 地址。"""

    for target in ("8.8.8.8", "1.1.1.1", "223.5.5.5"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect((target, 80))
                ip = sock.getsockname()[0]
                if _is_lan_ip(ip):
                    return ip
        except Exception:
            continue
    return None


def _is_lan_ip(ip: str) -> bool:
    """过滤回环地址和无效自动地址。"""

    return not (
        ip.startswith("127.")
        or ip.startswith("169.254.")
        or ip == "0.0.0.0"
        or ":" in ip
    )


def start_lan_monitor(
    service: Any,
    settings: Any,
    host: str = DEFAULT_HOST,
    port: int | None = None,
    password: str | None = None,
) -> LanRemoteMonitor | None:
    """
    供 main.py 调用的入口函数。

    FastAPI/uvicorn 缺失时只打印提示，不影响原 Qt 工程运行。
    """

    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
    except Exception:
        print("[LAN监控] 依赖缺失，远程网页未启动。请执行：pip install fastapi uvicorn")
        return None

    selected_port = int(port or os.getenv("LAN_MONITOR_PORT", DEFAULT_PORT))
    selected_password = password if password is not None else os.getenv("LAN_MONITOR_PASSWORD", "")
    config = RemoteMonitorConfig(host=host, port=selected_port, password=str(selected_password or ""))
    monitor = LanRemoteMonitor(service, settings, config)
    monitor.start()
    return monitor


HTML_PAGE = r"""
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>局域网工控远程监控</title>
  <style>
    :root {
      --primary: #165DFF;
      --bg: #F5F7FA;
      --card: #FFFFFF;
      --text: #1D2129;
      --sub: #4E5969;
      --muted: #86909C;
      --line: #E5E6EB;
      --ok: #00B42A;
      --alarm: #F53F3F;
      --warn: #FF7D00;
      --offline: #C9CDD4;
      --blue-soft: #E8F3FF;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font-family: "Microsoft YaHei", "Source Han Sans SC", Arial, sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    button, input { font: inherit; }
    .app { max-width: 1440px; margin: 0 auto; padding: 12px; }
    .topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 12px 14px;
      border-bottom: 1px solid var(--line);
      background: var(--card);
      position: sticky;
      top: 0;
      z-index: 10;
    }
    .title { font-size: 18px; font-weight: 800; color: var(--primary); }
    .subtitle { font-size: 12px; color: var(--muted); font-family: Consolas, monospace; text-align: right; }
    .nav { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 12px 0; }
    .nav button {
      border: 1px solid var(--line);
      background: var(--card);
      color: var(--sub);
      border-radius: 8px;
      padding: 11px 10px;
      font-weight: 700;
    }
    .nav button.active { background: var(--primary); color: #fff; border-color: var(--primary); }
    .grid { display: grid; grid-template-columns: 1fr; gap: 12px; }
    .card {
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      box-shadow: 0 2px 10px rgba(29, 33, 41, 0.04);
    }
    .section-title {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 10px;
      font-size: 15px;
      font-weight: 800;
      color: var(--text);
    }
    .mono { font-family: Consolas, "Roboto Mono", monospace; }
    .status-row { display: flex; flex-wrap: wrap; gap: 8px; }
    .status-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 7px 9px;
      border-radius: 999px;
      background: #F7FAFF;
      border: 1px solid var(--line);
      font-size: 12px;
      color: var(--sub);
      white-space: nowrap;
    }
    .lamp { width: 11px; height: 11px; border-radius: 50%; background: var(--offline); box-shadow: 0 0 0 3px rgba(201,205,212,.22); }
    .lamp.ok { background: var(--ok); box-shadow: 0 0 0 3px rgba(0,180,42,.16); }
    .lamp.alarm { background: var(--alarm); box-shadow: 0 0 0 3px rgba(245,63,63,.16); }
    .process {
      position: relative;
      min-height: 270px;
      overflow: hidden;
      background: linear-gradient(180deg, #FFFFFF 0%, #F7FAFF 100%);
      border-radius: 8px;
      border: 1px solid var(--line);
      padding: 12px 8px 86px;
    }
    .pipe {
      position: absolute;
      left: 34px;
      right: 34px;
      top: 82px;
      height: 8px;
      background: var(--primary);
      border-radius: 999px;
    }
    .pipe::after {
      content: "";
      position: absolute;
      left: 64%;
      top: -7px;
      border-left: 18px solid var(--primary);
      border-top: 11px solid transparent;
      border-bottom: 11px solid transparent;
    }
    .unit {
      position: absolute;
      display: grid;
      place-items: center;
      border: 2px solid var(--primary);
      background: #fff;
      color: var(--primary);
      font-weight: 800;
      box-shadow: 0 2px 8px rgba(22,93,255,.10);
      font-size: 20px;
      line-height: 1;
    }
    .pump { left: 13%; top: 58px; width: 48px; height: 48px; border-radius: 50%; transform: translateX(-50%); }
    .valve { left: 36%; top: 60px; width: 48px; height: 44px; border-radius: 8px; transform: translateX(-50%) skewX(-14deg); }
    .meter { left: 60%; top: 56px; width: 50px; height: 52px; border-radius: 12px; transform: translateX(-50%); }
    .tank {
      position: absolute;
      left: 86%;
      top: 42px;
      width: 48px;
      height: 112px;
      border: 3px solid var(--primary);
      border-radius: 10px;
      background: #fff;
      overflow: hidden;
      transform: translateX(-50%);
    }
    .tank-fill {
      position: absolute;
      left: 5px;
      right: 5px;
      bottom: 5px;
      height: 0%;
      border-radius: 7px;
      background: linear-gradient(180deg, #9FDBFF, #165DFF);
      transition: height .35s ease;
    }
    .unit-label {
      position: absolute;
      top: 162px;
      width: 64px;
      text-align: center;
      font-size: 12px;
      color: var(--sub);
      font-weight: 700;
      line-height: 1.25;
    }
    .pump-label { left: 13%; transform: translateX(-50%); }
    .valve-label { left: 36%; transform: translateX(-50%); }
    .meter-label { left: 60%; transform: translateX(-50%); }
    .tank-label { left: 86%; transform: translateX(-50%); }
    .process-data {
      position: absolute;
      left: 10px;
      right: 10px;
      bottom: 10px;
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
    }
    .mini {
      border: 1px solid var(--line);
      border-radius: 7px;
      background: #fff;
      padding: 7px 6px;
      min-width: 0;
    }
    .mini span { display: block; color: var(--muted); font-size: 11px; }
    .mini strong { display: block; margin-top: 2px; font-size: 14px; font-family: Consolas, monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .metric-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    .metric {
      border: 1px solid var(--line);
      border-radius: 7px;
      padding: 9px;
      min-width: 0;
      background: #fff;
    }
    .metric label { display: block; color: var(--muted); font-size: 12px; margin-bottom: 4px; }
    .metric value { display: block; font-family: Consolas, monospace; font-size: 20px; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .metric.alert { border-color: rgba(245,63,63,.55); background: #FFF1F0; }
    .progress {
      height: 12px;
      background: #E5E6EB;
      border-radius: 999px;
      overflow: hidden;
      margin-top: 8px;
    }
    .progress div { height: 100%; width: 0%; background: linear-gradient(90deg, var(--primary), #00B42A); transition: width .25s ease; }
    #trendChart { width: 100%; height: 270px; }
    .form-grid { display: grid; grid-template-columns: 1fr; gap: 12px; }
    .field {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px;
      background: #fff;
    }
    .field label {
      display: flex;
      justify-content: space-between;
      color: var(--sub);
      font-weight: 700;
      font-size: 13px;
      margin-bottom: 8px;
    }
    .field input[type="number"], .field input[type="password"] {
      width: 100%;
      border: 1px solid #C9CDD4;
      border-radius: 7px;
      min-height: 42px;
      padding: 8px 10px;
      color: var(--text);
      background: #fff;
      font-family: Consolas, monospace;
      font-size: 17px;
      outline: none;
    }
    .field input[type="number"]:focus, .field input[type="password"]:focus {
      border-color: var(--primary);
      box-shadow: 0 0 0 3px rgba(22,93,255,.12);
    }
    .field input[type="range"] { width: 100%; accent-color: var(--primary); margin-top: 10px; }
    .actions { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 12px; }
    .btn {
      border: 1px solid var(--line);
      border-radius: 8px;
      min-height: 44px;
      padding: 10px 12px;
      font-weight: 800;
      background: #fff;
      color: var(--sub);
    }
    .btn.primary { background: var(--primary); border-color: var(--primary); color: #fff; }
    .btn:disabled { background: var(--offline); border-color: var(--offline); color: #fff; }
    .toast {
      position: fixed;
      left: 12px;
      right: 12px;
      bottom: 14px;
      z-index: 30;
      padding: 12px;
      border-radius: 9px;
      background: var(--text);
      color: #fff;
      font-weight: 700;
      opacity: 0;
      transform: translateY(16px);
      transition: all .22s ease;
      pointer-events: none;
    }
    .toast.show { opacity: 1; transform: translateY(0); }
    .toast.ok { background: var(--ok); }
    .toast.bad { background: var(--alarm); }
    .hidden { display: none !important; }
    @media (orientation: landscape) and (min-width: 760px) {
      .grid { grid-template-columns: minmax(0, 1.15fr) minmax(360px, .85fr); align-items: start; }
      .monitor-grid { grid-template-columns: minmax(0, 1fr) minmax(320px, .8fr); }
      .process { min-height: 300px; }
      .pipe { left: 52px; right: 56px; top: 104px; height: 10px; }
      .pipe::after {
        left: 58%;
        top: -8px;
        border-left-width: 22px;
        border-top-width: 13px;
        border-bottom-width: 13px;
      }
      .pump { left: 16px; top: 70px; width: 66px; height: 66px; transform: none; }
      .valve { left: 30%; top: 76px; width: 72px; height: 56px; transform: skewX(-14deg); }
      .meter { left: 55%; top: 68px; width: 78px; height: 74px; transform: none; }
      .tank { left: auto; right: 14px; top: 44px; width: 76px; height: 126px; transform: none; }
      .unit-label { top: 146px; width: 90px; }
      .pump-label { left: 4px; transform: none; }
      .valve-label { left: calc(30% - 8px); transform: none; }
      .meter-label { left: calc(55% - 6px); transform: none; }
      .tank-label { left: auto; right: 5px; transform: none; }
      #trendChart { height: 310px; }
      .form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .card.span2 { grid-column: span 2; }
    }
    @media (min-width: 1100px) {
      .app { padding: 16px; }
      .metric-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      #trendChart { height: 360px; }
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div>
      <div class="title">局域网工控远程监控</div>
      <div class="subtitle">FastAPI · LAN · 500ms 刷新</div>
    </div>
    <div class="subtitle">更新时间<br><span id="updateTime" class="mono">--</span></div>
  </div>

  <main class="app">
    <div class="nav">
      <button id="tabMonitor" class="active" onclick="showTab('monitor')">工艺流程监视</button>
      <button id="tabSetting" onclick="showTab('setting')">参数设置</button>
    </div>

    <section id="monitorPage" class="grid monitor-grid">
      <div class="card">
        <div class="section-title">
          <span>工艺流程图</span>
          <span class="status-row">
            <span class="status-pill"><i id="lampPc" class="lamp ok"></i>PC</span>
            <span class="status-pill"><i id="lampPlc" class="lamp"></i>PLC</span>
            <span class="status-pill"><i id="lampLoop" class="lamp"></i>控制循环</span>
          </span>
        </div>
        <div class="process">
          <div class="pipe"></div>
          <div class="unit pump">泵</div>
          <div class="unit valve">阀</div>
          <div class="unit meter">FT</div>
          <div class="tank"><div id="tankFill" class="tank-fill"></div></div>
          <div class="unit-label pump-label">水泵</div>
          <div class="unit-label valve-label">调节阀</div>
          <div class="unit-label meter-label">流量计</div>
          <div class="unit-label tank-label">水箱</div>
          <div class="process-data">
            <div class="mini"><span>阀门开度</span><strong id="miniValve">-- %</strong></div>
            <div class="mini"><span>流量 PV</span><strong id="miniPv">-- L/min</strong></div>
            <div class="mini"><span>液位</span><strong id="miniLevel">-- cm</strong></div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="section-title"><span>实时参数</span><span id="modeText" class="subtitle">--</span></div>
        <div class="metric-grid">
          <div id="pvCard" class="metric"><label>流量 PV</label><value id="pvValue">--</value></div>
          <div class="metric"><label>流量 SP</label><value id="spValue">--</value></div>
          <div class="metric"><label>阀门实际开度</label><value id="valveValue">--</value><div class="progress"><div id="valveBar"></div></div></div>
          <div class="metric"><label>PID P 项</label><value id="pTerm">--</value></div>
          <div class="metric"><label>PID I 项</label><value id="iTerm">--</value></div>
          <div class="metric"><label>PID D 项</label><value id="dTerm">--</value></div>
          <div class="metric"><label>Kp / Ki / Kd</label><value id="pidValue">--</value></div>
          <div class="metric"><label>原始电流</label><value id="rawValue">--</value></div>
          <div class="metric"><label>设备状态</label><value id="msgValue">--</value></div>
        </div>
      </div>

      <div class="card span2">
        <div class="section-title"><span>PV / SP 实时趋势</span><span class="subtitle">滚动窗口 120 点</span></div>
        <div id="trendChart"></div>
      </div>
    </section>

    <section id="settingPage" class="grid hidden">
      <div class="card">
        <div class="section-title"><span>参数设置</span><span id="lockText" class="subtitle">--</span></div>
        <div class="form-grid">
          <div class="field">
            <label><span>阀门设定开度</span><b id="valveHint">0-100%</b></label>
            <input id="inValve" type="number" min="0" max="100" step="0.1">
            <input id="slValve" type="range" min="0" max="100" step="0.1">
          </div>
          <div class="field">
            <label><span>流量设定值 SP</span><b id="spHint">--</b></label>
            <input id="inSp" type="number" step="0.01">
            <input id="slSp" type="range" step="0.01">
          </div>
          <div class="field">
            <label><span>Kp</span><b>0-999</b></label>
            <input id="inKp" type="number" min="0" max="999" step="0.001">
            <input id="slKp" type="range" min="0" max="999" step="0.1">
          </div>
          <div class="field">
            <label><span>Ki</span><b>0-999</b></label>
            <input id="inKi" type="number" min="0" max="999" step="0.001">
            <input id="slKi" type="range" min="0" max="999" step="0.1">
          </div>
          <div class="field">
            <label><span>Kd</span><b>0-999</b></label>
            <input id="inKd" type="number" min="0" max="999" step="0.001">
            <input id="slKd" type="range" min="0" max="999" step="0.1">
          </div>
          <div class="field">
            <label><span>参数修改密码</span><b id="passwordState">可选</b></label>
            <input id="inPassword" type="password" autocomplete="current-password" placeholder="未启用密码可留空">
          </div>
        </div>
        <div class="actions">
          <button id="submitBtn" class="btn primary" onclick="submitParams()">确认下发</button>
          <button class="btn" onclick="resetForm()">重置为当前实时参数</button>
        </div>
      </div>

      <div class="card">
        <div class="section-title"><span>当前实时参数</span><span class="subtitle">提交前请核对</span></div>
        <div class="metric-grid">
          <div class="metric"><label>PV</label><value id="nowPv">--</value></div>
          <div class="metric"><label>SP</label><value id="nowSp">--</value></div>
          <div class="metric"><label>OUT</label><value id="nowOut">--</value></div>
          <div class="metric"><label>Kp</label><value id="nowKp">--</value></div>
          <div class="metric"><label>Ki</label><value id="nowKi">--</value></div>
          <div class="metric"><label>Kd</label><value id="nowKd">--</value></div>
        </div>
      </div>
    </section>
  </main>

  <div id="toast" class="toast"></div>

  <script>
    // 轻量 ECharts 兼容层：只实现本页面需要的折线图 setOption/resize，避免依赖外网静态资源。
    class MiniEChart {
      constructor(el) {
        this.el = el;
        this.canvas = document.createElement('canvas');
        this.canvas.style.width = '100%';
        this.canvas.style.height = '100%';
        this.el.innerHTML = '';
        this.el.appendChild(this.canvas);
        this.option = { series: [] };
        window.addEventListener('resize', () => this.resize());
        this.resize();
      }
      resize() {
        const rect = this.el.getBoundingClientRect();
        const ratio = window.devicePixelRatio || 1;
        this.canvas.width = Math.max(320, rect.width) * ratio;
        this.canvas.height = Math.max(220, rect.height) * ratio;
        this.canvas.getContext('2d').setTransform(ratio, 0, 0, ratio, 0, 0);
        this.draw();
      }
      setOption(option) { this.option = option || this.option; this.draw(); }
      draw() {
        const ctx = this.canvas.getContext('2d');
        const w = this.canvas.clientWidth;
        const h = this.canvas.clientHeight;
        ctx.clearRect(0, 0, w, h);
        ctx.fillStyle = '#FFFFFF';
        ctx.fillRect(0, 0, w, h);
        const pad = { l: 42, r: 16, t: 24, b: 32 };
        const plotW = w - pad.l - pad.r;
        const plotH = h - pad.t - pad.b;
        const series = this.option.series || [];
        const all = series.flatMap(s => s.data || []).map(p => Number(p[1])).filter(Number.isFinite);
        let minY = all.length ? Math.min(...all) : 0;
        let maxY = all.length ? Math.max(...all) : 10;
        if (Math.abs(maxY - minY) < 1e-6) { maxY += 1; minY -= 1; }
        const padding = (maxY - minY) * 0.12;
        minY -= padding; maxY += padding;
        ctx.strokeStyle = '#E5E6EB';
        ctx.lineWidth = 1;
        ctx.fillStyle = '#86909C';
        ctx.font = '12px Consolas';
        for (let i = 0; i <= 5; i++) {
          const y = pad.t + plotH * i / 5;
          ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
          const label = (maxY - (maxY - minY) * i / 5).toFixed(1);
          ctx.fillText(label, 4, y + 4);
        }
        ctx.strokeStyle = '#86909C';
        ctx.beginPath(); ctx.moveTo(pad.l, pad.t); ctx.lineTo(pad.l, h - pad.b); ctx.lineTo(w - pad.r, h - pad.b); ctx.stroke();
        series.forEach((s, si) => {
          const data = s.data || [];
          if (!data.length) return;
          ctx.strokeStyle = s.color || ['#00B42A', '#165DFF', '#FF7D00'][si % 3];
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          data.forEach((p, i) => {
            const x = pad.l + (data.length === 1 ? plotW : plotW * i / (data.length - 1));
            const y = pad.t + plotH * (1 - (Number(p[1]) - minY) / (maxY - minY));
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          });
          ctx.stroke();
        });
        let lx = w - pad.r - 150;
        series.forEach((s, i) => {
          const y = pad.t + i * 20;
          ctx.fillStyle = s.color || '#165DFF';
          ctx.fillRect(lx, y - 9, 18, 4);
          ctx.fillStyle = '#4E5969';
          ctx.fillText(s.name || `S${i+1}`, lx + 26, y - 5);
        });
        ctx.fillStyle = '#4E5969';
        ctx.fillText('时间', w - 44, h - 10);
        ctx.save();
        ctx.translate(12, 88);
        ctx.rotate(-Math.PI / 2);
        ctx.fillText('流量 L/min', 0, 0);
        ctx.restore();
      }
    }
    window.echarts = { init: el => new MiniEChart(el) };
  </script>

  <script>
    const state = {
      latest: null,
      history: [],
      chart: echarts.init(document.getElementById('trendChart')),
      activeTab: 'monitor',
      submitting: false,
      valveAlarmOpen: false,
      lastValveAlarmClosedAt: 0
    };

    const $ = id => document.getElementById(id);
    const fmt = (v, n = 2) => Number.isFinite(Number(v)) ? Number(v).toFixed(n) : '--';

    function showTab(name) {
      state.activeTab = name;
      $('monitorPage').classList.toggle('hidden', name !== 'monitor');
      $('settingPage').classList.toggle('hidden', name !== 'setting');
      $('tabMonitor').classList.toggle('active', name === 'monitor');
      $('tabSetting').classList.toggle('active', name === 'setting');
      setTimeout(() => state.chart.resize(), 50);
    }

    function setLamp(id, status) {
      const el = $(id);
      el.className = 'lamp ' + (status === 'ok' ? 'ok' : status === 'alarm' ? 'alarm' : '');
    }

    function toast(message, ok = true) {
      const el = $('toast');
      el.textContent = message;
      el.className = 'toast show ' + (ok ? 'ok' : 'bad');
      setTimeout(() => el.className = 'toast', 2600);
    }

    function maybeShowValveOpeningAlarm(d) {
      const valve = Number(d.valve_out);
      if (!Number.isFinite(valve) || valve <= 95) return;
      const now = Date.now();
      if (state.valveAlarmOpen || now - state.lastValveAlarmClosedAt < 10000) return;
      state.valveAlarmOpen = true;
      setTimeout(() => {
        try {
          alert(`阀门开度报警：当前阀门开度 ${fmt(valve, 1)}%，已超过 95%。`);
        } finally {
          state.lastValveAlarmClosedAt = Date.now();
          state.valveAlarmOpen = false;
        }
      }, 0);
    }

    function syncInput(numberId, sliderId, digits = 2) {
      const n = $(numberId), s = $(sliderId);
      n.addEventListener('input', () => { if (n.value !== '') s.value = n.value; });
      s.addEventListener('input', () => { n.value = Number(s.value).toFixed(digits); });
    }

    syncInput('inValve', 'slValve', 1);
    syncInput('inSp', 'slSp', 2);
    syncInput('inKp', 'slKp', 3);
    syncInput('inKi', 'slKi', 3);
    syncInput('inKd', 'slKd', 3);

    async function fetchRealtime() {
      try {
        const res = await fetch('/api/realtime', { cache: 'no-store' });
        const payload = await res.json();
        if (!payload.ok) throw new Error(payload.message || '读取失败');
        state.latest = payload;
        render(payload);
      } catch (err) {
        setLamp('lampPlc', 'alarm');
        $('msgValue').textContent = 'Web通信异常';
        console.error(err);
      }
    }

    function render(payload) {
      const d = payload.data;
      const pid = d.pid;
      const limits = d.limits;
      const pvPercent = Math.max(0, Math.min(100, (d.level - limits.level_low) / Math.max(0.0001, limits.level_high - limits.level_low) * 100));
      $('updateTime').textContent = payload.timestamp || payload.server_time || '--';
      $('modeText').textContent = `${d.mode === 'auto' ? '自动' : '手动'} · ${d.device.mode}`;

      setLamp('lampPc', 'ok');
      setLamp('lampPlc', d.connected ? 'ok' : 'alarm');
      setLamp('lampLoop', d.running ? 'ok' : '');

      $('tankFill').style.height = `${pvPercent}%`;
      $('miniValve').textContent = `${fmt(d.valve_out, 1)} %`;
      $('miniPv').textContent = `${fmt(d.pv, 2)} L/min`;
      $('miniLevel').textContent = `${fmt(d.level, 1)} cm`;

      $('pvValue').textContent = `${fmt(d.pv, 2)} L/min`;
      $('spValue').textContent = `${fmt(d.sp, 2)} L/min`;
      $('valveValue').textContent = `${fmt(d.valve_out, 1)} %`;
      $('valveBar').style.width = `${Math.max(0, Math.min(100, d.valve_out))}%`;
      maybeShowValveOpeningAlarm(d);
      $('pTerm').textContent = fmt(pid.p_term, 3);
      $('iTerm').textContent = fmt(pid.i_term, 3);
      $('dTerm').textContent = fmt(pid.d_term, 3);
      $('pidValue').textContent = `${fmt(pid.kp, 3)} / ${fmt(pid.ki, 3)} / ${fmt(pid.kd, 3)}`;
      $('rawValue').textContent = `${fmt(d.flow_raw_ma, 2)} mA`;
      $('msgValue').textContent = d.message || '--';
      $('pvCard').classList.toggle('alert', !!d.alarm.pv_alarm);

      $('nowPv').textContent = `${fmt(d.pv, 2)} L/min`;
      $('nowSp').textContent = `${fmt(d.sp, 2)} L/min`;
      $('nowOut').textContent = `${fmt(d.valve_out, 1)} %`;
      $('nowKp').textContent = fmt(pid.kp, 3);
      $('nowKi').textContent = fmt(pid.ki, 3);
      $('nowKd').textContent = fmt(pid.kd, 3);
      $('lockText').textContent = payload.password_enabled ? '参数修改需密码' : '参数修改未启用密码';
      $('passwordState').textContent = payload.password_enabled ? '必填' : '可留空';

      $('inSp').min = limits.sp_low;
      $('inSp').max = limits.sp_high;
      $('slSp').min = limits.sp_low;
      $('slSp').max = limits.sp_high;
      $('spHint').textContent = `${fmt(limits.sp_low, 2)}-${fmt(limits.sp_high, 2)} L/min`;

      state.history.push({ t: payload.timestamp || payload.server_time, pv: Number(d.pv), sp: Number(d.sp) });
      if (state.history.length > 120) state.history.shift();
      state.chart.setOption({
        series: [
          { name: 'PV', color: '#00B42A', data: state.history.map((p, i) => [i, p.pv]) },
          { name: 'SP', color: '#165DFF', data: state.history.map((p, i) => [i, p.sp]) }
        ]
      });
    }

    function resetForm() {
      if (!state.latest) return;
      const d = state.latest.data, p = d.pid;
      $('inValve').value = fmt(d.valve_set, 1); $('slValve').value = d.valve_set;
      $('inSp').value = fmt(d.sp, 2); $('slSp').value = d.sp;
      $('inKp').value = fmt(p.kp, 3); $('slKp').value = p.kp;
      $('inKi').value = fmt(p.ki, 3); $('slKi').value = p.ki;
      $('inKd').value = fmt(p.kd, 3); $('slKd').value = p.kd;
      toast('已恢复为当前实时参数', true);
    }

    async function submitParams() {
      if (state.submitting) return;
      const params = {
        valve_set: $('inValve').value,
        sp: $('inSp').value,
        kp: $('inKp').value,
        ki: $('inKi').value,
        kd: $('inKd').value
      };
      const text = `确认下发以下参数？\n阀门=${params.valve_set}%\nSP=${params.sp} L/min\nKp=${params.kp}, Ki=${params.ki}, Kd=${params.kd}`;
      if (!confirm(text)) return;
      state.submitting = true;
      $('submitBtn').disabled = true;
      try {
        const res = await fetch('/api/modify_param', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ password: $('inPassword').value, params })
        });
        const payload = await res.json();
        toast(payload.message || (payload.ok ? '下发成功' : '下发失败'), !!payload.ok);
        if (payload.ok) setTimeout(fetchRealtime, 150);
      } catch (err) {
        toast(`提交失败：${err}`, false);
      } finally {
        state.submitting = false;
        $('submitBtn').disabled = false;
      }
    }

    fetchRealtime().then(resetForm);
    setInterval(fetchRealtime, 500);
  </script>
</body>
</html>
"""


def _standalone_main() -> int:
    """单文件独立运行入口：启动仿真控制服务和 Web 监控，不显示 Qt 主窗口。"""

    from pathlib import Path

    from app.qt_compat import QApplication, QTimer, exec_app
    from app.settings import load_settings
    from communication.simulator import SimulatedPlantClient
    from control.controller_service import ControllerService

    app = QApplication(sys.argv)
    config_path = Path(__file__).resolve().parent / "config" / "default_config.yaml"
    settings = load_settings(config_path)
    settings.device.mode = "simulator"
    service = ControllerService(SimulatedPlantClient(settings), settings, config_path)
    monitor = start_lan_monitor(service, settings)
    if monitor is not None:
        app.aboutToQuit.connect(monitor.stop)
    QTimer.singleShot(100, service.start)
    return exec_app(app)


if __name__ == "__main__":
    raise SystemExit(_standalone_main())
