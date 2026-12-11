import os
import time
from typing import Optional, TextIO

METRICS_FILE = os.path.join(os.path.dirname(__file__), "metrics.txt")
_fh: Optional[TextIO] = None
_path: Optional[str] = None
_sec = -1
_ts = ""


def log_metric(metric_name: str, value) -> None:
    global _fh, _path, _sec, _ts
    try:
        now = int(time.time())
        if now != _sec:
            _sec, _ts = now, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        if _fh is None or _path != METRICS_FILE:
            if _fh:
                _fh.close()
            _fh, _path = open(METRICS_FILE, "a", buffering=8192), METRICS_FILE
        _fh.write(f"[{_ts}] {metric_name}: {value}\n")
    except OSError:
        pass
