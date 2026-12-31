"""Unified SHA-256 Content-Addressed Storage (CAS) for JSON snapshots and binary media blobs.

Persists immutable media artifacts (`visual/*.mp4`, `visual_thumbs/*.webp`, `visual_src/*.html`,
`audio/*.wav`, and `*.meta.json` sidecars) under `runtime_data/cas/` keyed strictly by content SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from app.core.state_dag import CASPool

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

__all__ = ["CASPool", "MediaCASStore", "compute_bytes_sha256", "compute_file_sha256"]


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 256)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class MediaCASStore:
    """SHA-256 content-addressed binary & sidecar store under `runtime_data/cas/`."""

    def __init__(self, cas_root: Path) -> None:
        self.cas_root = cas_root
        self.cas_root.mkdir(parents=True, exist_ok=True)
        self.json_pool = CASPool(cas_root)

    def _subdir(self, bucket: str) -> Path:
        clean_bucket = bucket.strip().strip("/\\")
        target = (self.cas_root / clean_bucket) if clean_bucket else self.cas_root
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _validate_digest(sha256_hex: str) -> str:
        cleaned = sha256_hex.strip().lower().removeprefix("sha256:")
        if not _SHA256_RE.match(cleaned):
            raise ValueError(f"Invalid SHA-256 CAS key: '{sha256_hex}'")
        return cleaned

    def put_bytes(self, data: bytes, *, bucket: str, ext: str) -> tuple[str, Path, bool]:
        """Store raw bytes by content SHA-256. Returns `(sha256_hex, stored_path, already_existed)`."""
        digest = compute_bytes_sha256(data)
        norm_ext = ext if ext.startswith(".") else f".{ext}"
        dest = self._subdir(bucket) / f"{digest}{norm_ext}"
        existed = dest.is_file()
        if not existed:
            tmp = dest.with_suffix(f"{norm_ext}.tmp")
            tmp.write_bytes(data)
            tmp.replace(dest)
        return digest, dest, existed

    def put_file(self, src_path: Path, *, bucket: str, ext: str | None = None) -> tuple[str, Path, bool]:
        """Store a file by content SHA-256. Returns `(sha256_hex, stored_path, already_existed)`."""
        if not src_path.is_file():
            raise FileNotFoundError(f"Cannot store missing file in CAS: {src_path.name}")
        digest = compute_file_sha256(src_path)
        resolved_ext = ext if ext is not None else (src_path.suffix or ".bin")
        norm_ext = resolved_ext if resolved_ext.startswith(".") else f".{resolved_ext}"
        dest = self._subdir(bucket) / f"{digest}{norm_ext}"
        existed = dest.is_file()
        if not existed:
            tmp = dest.with_suffix(f"{norm_ext}.tmp")
            shutil.copy2(src_path, tmp)
            tmp.replace(dest)
        return digest, dest, existed

    def put_keyed_file(
        self,
        key_sha256: str,
        src_path: Path,
        *,
        bucket: str,
        ext: str,
    ) -> Path:
        """Store a rendered media artifact under a deterministic recipe SHA-256 key."""
        clean_key = self._validate_digest(key_sha256)
        norm_ext = ext if ext.startswith(".") else f".{ext}"
        dest = self._subdir(bucket) / f"{clean_key}{norm_ext}"
        if not dest.is_file():
            tmp = dest.with_suffix(f"{norm_ext}.tmp")
            shutil.copy2(src_path, tmp)
            tmp.replace(dest)
        return dest

    def has_blob(self, sha256_hex: str, *, bucket: str, ext: str) -> bool:
        try:
            clean_key = self._validate_digest(sha256_hex)
        except ValueError:
            return False
        norm_ext = ext if ext.startswith(".") else f".{ext}"
        return (self._subdir(bucket) / f"{clean_key}{norm_ext}").is_file()

    def get_blob_path(self, sha256_hex: str, *, bucket: str, ext: str) -> Path:
        clean_key = self._validate_digest(sha256_hex)
        norm_ext = ext if ext.startswith(".") else f".{ext}"
        path = self._subdir(bucket) / f"{clean_key}{norm_ext}"
        if not path.is_file():
            raise KeyError(f"CAS media blob not found: {bucket}/{clean_key}{norm_ext}")
        return path

    def put_sidecar_meta(
        self,
        sha256_hex: str,
        meta: dict[str, Any],
        *,
        bucket: str,
    ) -> Path:
        clean_key = self._validate_digest(sha256_hex)
        meta_path = self._subdir(bucket) / f"{clean_key}.meta.json"
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return meta_path

    def get_sidecar_meta(self, sha256_hex: str, *, bucket: str) -> dict[str, Any] | None:
        clean_key = self._validate_digest(sha256_hex)
        meta_path = self._subdir(bucket) / f"{clean_key}.meta.json"
        if not meta_path.is_file():
            return None
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            return None
