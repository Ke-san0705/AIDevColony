"""File-only compatibility for user preferences. Never used for policy or API input."""
import json
import logging
import re
import tomllib
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from backend.events import check_sensitive_fields

VERSION = 1
_lock = RLock()


def _replace(path: Path, content: bytes, original: bytes | None) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        stream.write(content)
    try:
        if original is not None and path.read_bytes() != original:
            raise OSError("settings changed during migration")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False).encode()


def load_settings(path: Path, keys, validate):
    with _lock:
        original = path.read_bytes()
        is_json = path.suffix == ".json"
        raw = original.decode("utf-8")
        data = json.loads(raw) if is_json else tomllib.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("invalid settings")
        check_sensitive_fields(data, event=False)
        version = data.get("config_version", 0)
        if type(version) is not int or version not in (0, VERSION):
            raise ValueError("unsupported config_version")
        if data.keys() - set(keys) - {"config_version"}:
            logging.getLogger(__name__).warning("未知の利用者設定を無視しました")
        result = validate({key: data[key] for key in keys if key in data})
        if version == 0:
            updated = {**data, "config_version": VERSION}
            if is_json:
                content = _encode(updated)
            else:
                # Keep comments, formatting and any future tables intact.
                if "config_version" in data:
                    raw = re.sub(r"""(?m)^[ \t]*["']?config_version["']?[ \t]*=[^#\r\n]*""",
                                 f"config_version = {VERSION}", raw, count=1)
                else:
                    raw = f"config_version = {VERSION}\n" + raw
                if tomllib.loads(raw) != updated:
                    raise ValueError("cannot safely migrate provider settings")
                content = raw.encode()
            with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".bak",
                                    delete=False) as backup:
                backup.write(original)
            _replace(path, content, original)
        return result


def save_wizard(path: Path, assignment):
    with _lock:
        data = {}
        if path.exists():
            load_settings(path, {"reviewer"}, type(assignment).model_validate)
            data = json.loads(path.read_bytes())
        _replace(path, _encode({**data, **assignment.model_dump(), "config_version": VERSION}), None)
