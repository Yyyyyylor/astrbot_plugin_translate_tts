"""Manifest-based cleanup for audio files actually returned by this plugin."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger("astrbot")


@dataclass(frozen=True, slots=True)
class RegisteredAudio:
    """Keep a preview bound to the file seen at synthesis time."""

    path: Path
    identity: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CleanupResult:
    checked_at: str
    deleted_files: int
    released_bytes: int
    error_types: tuple[str, ...] = ()


class AudioFileRegistry:
    def __init__(self, manifest: Path, allowed_roots: list[Path]) -> None:
        self.manifest = manifest
        self.allowed_roots = tuple(root.resolve() for root in allowed_roots)
        self._lock = asyncio.Lock()
        self.last_result: CleanupResult | None = None

    def _safe_file(self, value: Any) -> Path | None:
        if not isinstance(value, (str, os.PathLike)):
            return None
        raw = os.fspath(value)
        if not isinstance(raw, str) or raw.lower().startswith(("http:", "https:")):
            return None
        candidate = Path(raw)
        try:
            if candidate.is_symlink() or not candidate.is_file():
                return None
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            return None
        if not any(resolved.is_relative_to(root) for root in self.allowed_roots):
            return None
        return resolved

    @staticmethod
    def _file_identity(stat: os.stat_result) -> tuple[int, ...]:
        return (
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
        )

    @classmethod
    def _registered_at(cls, record: Any, stat: os.stat_result) -> float | None:
        created = record.get("registered_at") if isinstance(record, dict) else record
        if type(created) not in (int, float) or not 0 <= created < float("inf"):
            return None
        if isinstance(record, dict):
            if record.get("identity") != list(cls._file_identity(stat)):
                return None
        elif max(stat.st_mtime, stat.st_ctime) > created:
            # Legacy manifests only recorded the time of registration.
            return None
        return created

    def _read(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.manifest.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}
        files = payload.get("files") if isinstance(payload, dict) else None
        return files if isinstance(files, dict) else {}

    def _write(self, files: dict[str, Any]) -> None:
        self.manifest.parent.mkdir(parents=True, exist_ok=True)
        temp = self.manifest.with_suffix(".tmp")
        temp.write_text(
            json.dumps({"files": files}, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temp, self.manifest)

    async def register(self, value: Any) -> RegisteredAudio | None:
        path = self._safe_file(value)
        if path is None:
            return None
        async with self._lock:
            files = self._read()
            identity = self._file_identity(path.stat())
            files[str(path)] = {
                "identity": identity,
                "registered_at": datetime.now(UTC).timestamp(),
            }
            self._write(files)
        return RegisteredAudio(path, identity)

    def resolve_registered(self, value: Any) -> Path | None:
        receipt = value if isinstance(value, RegisteredAudio) else None
        path = self._safe_file(receipt.path if receipt else value)
        if path is None:
            return None
        try:
            record = self._read().get(str(path))
            stat = path.stat()
            if receipt and receipt.identity != self._file_identity(stat):
                return None
            return path if self._registered_at(record, stat) is not None else None
        except OSError:
            return None

    def open_download(self, receipt: RegisteredAudio) -> Iterator[bytes] | None:
        """Validate the open file and stream that handle, never reopen its path."""
        path = self.resolve_registered(receipt)
        if path is None:
            return None

        def opener(name: str, flags: int) -> int:
            return os.open(
                name,
                flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
            )

        try:
            audio = open(path, "rb", opener=opener)  # noqa: SIM115 - chunks owns the handle
        except OSError:
            return None
        try:
            if self._file_identity(os.fstat(audio.fileno())) != receipt.identity:
                audio.close()
                return None
        except OSError:
            audio.close()
            return None

        def chunks() -> Iterator[bytes]:
            with audio:
                while True:
                    chunk = audio.read(64 * 1024)
                    if (
                        self._file_identity(os.fstat(audio.fileno()))
                        != receipt.identity
                    ):
                        raise OSError("preview audio changed during download")
                    if not chunk:
                        break
                    yield chunk

        return chunks()

    @classmethod
    def _unlink_unchanged(cls, path: Path, expected: os.stat_result) -> bool:
        """Recheck the directory entry immediately before deletion."""
        if os.unlink in os.supports_dir_fd and os.stat in os.supports_dir_fd:
            flags = (
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )
            parent = os.open(path.parent, flags)
            try:
                current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                if cls._file_identity(current) != cls._file_identity(expected):
                    return False
                os.unlink(path.name, dir_fd=parent)
            finally:
                os.close(parent)
        else:
            if cls._file_identity(path.lstat()) != cls._file_identity(expected):
                return False
            path.unlink()
        return True

    async def cleanup(
        self, retention_days: int, *, now: datetime | None = None
    ) -> CleanupResult:
        current = now or datetime.now(UTC)
        cutoff = (current - timedelta(days=retention_days)).timestamp()
        deleted = released = 0
        errors: set[str] = set()
        async with self._lock:
            files = self._read()
            retained: dict[str, Any] = {}
            for raw, record in files.items():
                path = self._safe_file(raw)
                if path is None or str(path) != raw:
                    continue
                try:
                    stat = path.stat()
                except OSError as exc:
                    errors.add(type(exc).__name__)
                    retained[raw] = record
                    continue
                created = self._registered_at(record, stat)
                if created is None:
                    continue
                if max(created, stat.st_mtime) > cutoff:
                    retained[raw] = record
                    continue
                try:
                    if not self._unlink_unchanged(path, stat):
                        continue
                except OSError as exc:
                    errors.add(type(exc).__name__)
                    retained[raw] = record
                else:
                    deleted += 1
                    released += stat.st_size
            self._write(retained)
        result = CleanupResult(
            current.isoformat(), deleted, released, tuple(sorted(errors))
        )
        self.last_result = result
        logger.info(
            "Translate TTS cleanup: deleted=%d bytes=%d errors=%s",
            deleted,
            released,
            ",".join(result.error_types) or "none",
        )
        return result

    def status(self, period: str) -> dict[str, Any]:
        intervals = {
            "12h": timedelta(hours=12),
            "daily": timedelta(days=1),
            "weekly": timedelta(days=7),
        }
        result = asdict(self.last_result) if self.last_result else None
        next_check = None
        if self.last_result and period in intervals:
            next_check = (
                datetime.fromisoformat(self.last_result.checked_at) + intervals[period]
            ).isoformat()
        return {"last": result, "next_check": next_check}


class CleanupScheduler:
    def __init__(
        self, registry: AudioFileRegistry, retention_days: int, period: str
    ) -> None:
        self.registry = registry
        self.retention_days = retention_days
        self.period = period
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="translate-tts-cleanup")

    async def _run(self) -> None:
        while True:
            try:
                await self.registry.cleanup(self.retention_days)
            except OSError as exc:
                logger.warning("Translate TTS cleanup failed: %s", type(exc).__name__)
            if self.period == "startup":
                return
            await asyncio.sleep(
                {"12h": 43200, "daily": 86400, "weekly": 604800}[self.period]
            )

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
