from __future__ import annotations

import csv
from pathlib import Path

from app.models import ProcessSnapshot


class CsvLogger:
    def __init__(self, directory: Path, enabled: bool = True) -> None:
        self.directory = directory
        self.enabled = enabled
        self.path: Path | None = None
        self._fh = None
        self._writer: csv.writer | None = None

    def start(self) -> None:
        if not self.enabled or self._fh:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        name = f"run_{__import__('datetime').datetime.now():%Y%m%d_%H%M%S}.csv"
        self.path = self.directory / name
        self._fh = self.path.open("w", encoding="utf-8-sig", newline="")
        self._writer = csv.writer(self._fh)
        self._writer.writerow(
            ["time", "sp", "flow_pv", "flow_ma", "level", "level_ma", "out", "mode", "connected", "message"]
        )

    def stop(self) -> None:
        if self._fh:
            self._fh.close()
        self._fh = None
        self._writer = None

    def write(self, snapshot: ProcessSnapshot) -> None:
        if not self.enabled:
            return
        if not self._writer:
            self.start()
        if not self._writer:
            return
        self._writer.writerow(
            [
                snapshot.timestamp.isoformat(timespec="milliseconds"),
                f"{snapshot.sp:.4f}",
                f"{snapshot.pv:.4f}",
                f"{snapshot.flow_raw_ma:.4f}",
                f"{snapshot.level:.4f}",
                f"{snapshot.level_raw_ma:.4f}",
                f"{snapshot.out:.4f}",
                snapshot.mode.value,
                int(snapshot.connected),
                snapshot.message,
            ]
        )
        if self._fh:
            self._fh.flush()
