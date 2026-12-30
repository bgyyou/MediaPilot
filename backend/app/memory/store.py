"""WorkBuddy Three-Tier Explicit Markdown Memory Store."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.memory.defaults import DEFAULT_CONTENTS, MEMORY_META
from app.schemas import MemoryDocument, MemoryTier, utc_now_iso, utc_today_str


class MemoryStore:
    """Stores PILOT_SOUL.md, TASTE_MEMORY.md, and FLIGHT_LOG.md as editable Markdown files."""

    def __init__(self, memory_dir: Path) -> None:
        self.memory_dir = memory_dir
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_defaults()

    def _path_for(self, tier: MemoryTier) -> Path:
        filename = MEMORY_META[tier][0]
        return self.memory_dir / filename

    def _ensure_defaults(self) -> None:
        for tier, default_text in DEFAULT_CONTENTS.items():
            path = self._path_for(tier)
            if not path.exists():
                path.write_text(default_text, encoding="utf-8")

    def read(self, tier: MemoryTier) -> MemoryDocument:
        path = self._path_for(tier)
        if not path.exists():
            self._ensure_defaults()
        filename, title, description = MEMORY_META[tier]
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0)
        return MemoryDocument(
            tier=tier,
            filename=filename,
            title=title,
            description=description,
            content=path.read_text(encoding="utf-8"),
            updated_at=mtime.isoformat().replace("+00:00", "Z"),
        )

    def read_all(self) -> list[MemoryDocument]:
        return [self.read(tier) for tier in (MemoryTier.SOUL, MemoryTier.TASTE, MemoryTier.FLIGHT_LOG)]

    def write(self, tier: MemoryTier, content: str) -> MemoryDocument:
        normalized = content.rstrip() + "\n"
        path = self._path_for(tier)
        path.write_text(normalized, encoding="utf-8")
        return self.read(tier)

    def append_flight_log(self, tag: str, message: str) -> MemoryDocument:
        doc = self.read(MemoryTier.FLIGHT_LOG)
        stamp = utc_now_iso()
        entry = f"- `[{stamp}]` `[{tag}]` {message.strip()}"
        updated = doc.content.rstrip() + "\n" + entry + "\n"
        return self.write(MemoryTier.FLIGHT_LOG, updated)

    @staticmethod
    def format_dated_taste_rule(raw_rule: str, date_str: str | None = None) -> str:
        cleaned = raw_rule.strip().lstrip("-").strip()
        stamp = date_str or utc_today_str()
        if cleaned.startswith("[20") and "]" in cleaned[:14]:
            return f"- {cleaned}"
        return f"- [{stamp}] {cleaned}"

    def distill(
        self,
        summary: str,
        taste_rule: str | None = None,
        *,
        dated: bool = True,
    ) -> list[MemoryDocument]:
        self.append_flight_log("DISTILL", summary)
        if taste_rule and taste_rule.strip():
            raw_clean = taste_rule.strip().lstrip("-").strip()
            taste = self.read(MemoryTier.TASTE)
            line = (
                self.format_dated_taste_rule(raw_clean)
                if dated
                else f"- {raw_clean}"
            )
            if raw_clean not in taste.content:
                self.write(MemoryTier.TASTE, taste.content.rstrip() + "\n" + line + "\n")
        return self.read_all()
