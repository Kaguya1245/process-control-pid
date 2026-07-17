from __future__ import annotations

import sys
from pathlib import Path

from app.qt_compat import QApplication, exec_app
from app.settings import load_settings
from communication.simulator import SimulatedPlantClient
from communication.s7_smart200 import S7Smart200Client
from control.controller_service import ControllerService
from ui.main_window import MainWindow


def create_client(settings):
    if settings.device.mode.lower() == "plc":
        
        return S7Smart200Client(settings)
    return SimulatedPlantClient(settings)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("单回路流量积分分离 PID 控制系统")

    config_path = Path(__file__).resolve().parent / "config" / "default_config.yaml"
    settings = load_settings(config_path)
    client = create_client(settings)
    service = ControllerService(client, settings, config_path)
    try:
        from lan_remote_monitor import start_lan_monitor

        app._lan_remote_monitor = start_lan_monitor(service, settings)
        if app._lan_remote_monitor is not None:
            app.aboutToQuit.connect(app._lan_remote_monitor.stop)
    except Exception as exc:
        print(f"[LAN监控] 启动失败，桌面工程继续运行：{exc}")
    window = MainWindow(service, settings)
    window.resize(1600, 900)
    window.showMaximized()
    return exec_app(app)


if __name__ == "__main__":
    raise SystemExit(main())
