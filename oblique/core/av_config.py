"""The audio/video offset of each sound output, in ``~/.config/oblique/config.toml``.

``$XDG_CONFIG_HOME`` moves the folder. The offsets are the ``[av_offset_ms]`` table, keyed by
device name. Whatever else the file holds is left as it is.
"""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from typing import Any

from oblique.core.errors import ObliqueError
from oblique.core.logger import warning

_TABLE = "av_offset_ms"


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "")
    folder = Path(base) if os.path.isabs(base) else Path.home() / ".config"
    return folder / "oblique" / "config.toml"


def stored_offset_ms(device: str) -> float:
    """The offset stored for *device*, 0 if there is none or the file cannot be read."""
    path = config_path()
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8")).get(_TABLE, {}).get(device, 0.0)
        return float(value)
    except FileNotFoundError:
        return 0.0
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        warning(f"Ignoring the audio/video offset in {path}: {exc}")
        return 0.0


def store_offset_ms(device: str, offset_ms: float) -> Path:
    """
    Store the offset of *device* and return the file's path.

    Only that entry's line is written. Raises ``ObliqueError`` and leaves the file alone if the
    result would not hold exactly the old content with the new value.
    """
    path = config_path()
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        old = tomllib.loads(text)
        new_text = _with_entry(text, device, offset_ms)
        expected = {**old, _TABLE: {**old.get(_TABLE, {}), device: float(offset_ms)}}
        if tomllib.loads(new_text) != expected:
            raise ValueError(f"its [{_TABLE}] table is laid out in a way that cannot be edited")
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".toml.tmp")
        draft.write_text(new_text, encoding="utf-8")
        draft.replace(path)
    except (OSError, ValueError, TypeError) as exc:
        raise ObliqueError(
            "IO_ERROR",
            f"Cannot store the audio/video offset in '{path}': {exc}",
            f"Add the line {_entry(device, offset_ms)} under [{_TABLE}] by hand.",
        ) from exc
    return path


def _entry(device: str, offset_ms: float) -> str:
    # A JSON string is a TOML basic string, except that TOML also wants DEL escaped.
    name = json.dumps(device, ensure_ascii=False).replace("\x7f", "\\u007f")
    return f"{name} = {float(offset_ms)}"


def _with_entry(text: str, device: str, offset_ms: float) -> str:
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if line.split("#")[0].strip() == f"[{_TABLE}]"), None)
    if header is None:
        lines += ([""] if lines else []) + [f"[{_TABLE}]", _entry(device, offset_ms)]
    else:
        end = next((i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        old = next((i for i in range(header + 1, end) if device in _parsed(lines[i])), None)
        if old is None:
            lines.insert(header + 1, _entry(device, offset_ms))
        else:
            lines[old] = _entry(device, offset_ms)
    return "\n".join(lines) + "\n"


def _parsed(line: str) -> dict[str, Any]:
    try:
        return tomllib.loads(line)
    except tomllib.TOMLDecodeError:
        return {}
