"""Versioned JSON documents and atomic writes in the private working directory."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import DataError


def write_text_atomically(path: str | Path, text: str) -> None:
    """Replace path with UTF-8 text; a failure leaves the previous file untouched.

    mkstemp creates the file readable by its owner only, and the rename keeps
    that, which is what account data should have.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output:
            output.write(text)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def write_json_atomically(path: str | Path, data: Any) -> None:
    write_text_atomically(path, dump_json(data))


def read_json(path: str | Path, what: str) -> dict[str, Any]:
    """Parse a JSON object; what names the file in the error, never its contents."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise DataError(f"{what}: {path} does not exist") from None
    except (OSError, ValueError):
        raise DataError(f"{what}: {path} cannot be read as JSON") from None
    if not isinstance(data, dict):
        raise DataError(f"{what}: {path} is not a JSON object")
    return data


def read_document(path: str | Path, kind: str, version: int) -> dict[str, Any] | None:
    """A document this package wrote, or None when there is none yet.

    A newer schema is refused rather than guessed at, so an old collector
    never rewrites (and truncates) what a newer one stored.
    """
    if not Path(path).exists():
        return None
    data = read_json(path, kind)
    if data.get("kind") != kind or type(data.get("schema_version")) is not int:
        raise DataError(f"{path} is not a {kind} file")
    if data["schema_version"] != version:
        raise DataError(f"{path} has {kind} schema {data['schema_version']}; this version supports {version}")
    return data
