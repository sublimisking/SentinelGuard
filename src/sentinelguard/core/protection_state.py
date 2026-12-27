import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def default_path():
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "SentinelGuard" / "protection_state.json"


def read_state(path=None):
    target = default_path() if path is None else Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(data, dict) or type(data.get("armed")) is not bool:
        raise ValueError("Geçersiz koruma durumu")
    if not isinstance(data.get("updated_at"), str):
        raise ValueError("Geçersiz kayıt zamanı")
    datetime.fromisoformat(data["updated_at"])
    return data["armed"]


def write_state(armed, path=None):
    target = default_path() if path is None else Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"armed": armed, "updated_at": datetime.now(timezone.utc).isoformat()}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(20):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                # Bekci dosyayi o anda okuyor olabilir.
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        Path(temporary).unlink(missing_ok=True)
