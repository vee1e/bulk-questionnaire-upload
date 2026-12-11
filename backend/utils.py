import os
import time
from typing import Optional, TextIO

METRICS_FILE = os.path.join(os.path.dirname(__file__), "metrics.txt")

_metrics_fh: Optional[TextIO] = None
_metrics_path: Optional[str] = None
_last_sec: int = -1
_last_ts: str = ""


def log_metric(metric_name: str, value) -> None:
    global _metrics_fh, _metrics_path, _last_sec, _last_ts
    try:
        now_sec = int(time.time())
        if now_sec != _last_sec:
            _last_sec = now_sec
            _last_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_sec))
        target = METRICS_FILE
        if _metrics_fh is None or _metrics_path != target:
            if _metrics_fh is not None:
                try:
                    _metrics_fh.close()
                except OSError:
                    pass
            _metrics_fh = open(target, "a", buffering=8192)
            _metrics_path = target
        _metrics_fh.write(f"[{_last_ts}] {metric_name}: {value}\n")
    except OSError:
        pass
