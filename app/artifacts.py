from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import orjson

from app.hashing import stable_sha256


@dataclass(frozen=True)
class ArtifactWriteResult:
    relative_path: str
    sha256: str
    byte_size: int


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def run_directory(self, run_id: str) -> Path:
        path = self.root / "runs" / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def delete_run_directory(self, run_id: str) -> None:
        shutil.rmtree(self.root / "runs" / run_id, ignore_errors=True)

    def write_json(self, relative_path: str, payload: Any) -> ArtifactWriteResult:
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        content = orjson.dumps(payload, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS)
        temp_path = path.parent / f".{path.name}.{uuid4().hex}.tmp"
        temp_path.write_bytes(content)
        temp_path.replace(path)
        return ArtifactWriteResult(
            relative_path=relative_path,
            sha256=stable_sha256(content),
            byte_size=len(content),
        )
