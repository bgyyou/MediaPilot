"""Layer 1 Full-Text Untruncated Parent Store (`backend/app/knowledge/parent_store.py`).

Enforces Stage 2 Knowledge Vault invariants:
  1. Physical directory isolation:
     `runtime_data/knowledge/packs/{pack_id}/{category}/{doc_id}.json`
     (or `{MEDIAPILOT_KNOWLEDGE_DIR}/{pack_id}/{category}/{doc_id}.json` when pointing at
     an out-of-repo `domain_packs` root).
  2. 100% full-text preservation (zero chunking, zero truncation) verified via SHA-256 on
     every write and read hydration.
  3. Deterministic SHA-256 deduplication per `(pack_id, category)`.
  4. Built-in evolution flywheel weights from Day 1:
     `win_score`, `adopted_count`, `rejected_count`, `outcome_status`,
     `conversion_notes`, `outlier_multiplier`.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from app.schemas import utc_now_iso

KnowledgeCategory = Literal[
    "viral_scripts",
    "boss_quotes",
    "delivery_ledger",
    "risk_blacklist",
    "visual_rhythm_dna",
]

OutcomeStatus = Literal["unknown", "viral", "converted", "flop"]

KNOWLEDGE_CATEGORIES: tuple[KnowledgeCategory, ...] = (
    "viral_scripts",
    "boss_quotes",
    "delivery_ledger",
    "risk_blacklist",
    "visual_rhythm_dna",
)

CATEGORY_HUMAN_LABELS: dict[KnowledgeCategory, str] = {
    "viral_scripts": "爆款参考",
    "boss_quotes": "老板原话",
    "delivery_ledger": "交付账本",
    "risk_blacklist": "禁用红线",
    "visual_rhythm_dna": "视觉配方",
}

_OUTCOME_BONUS: dict[OutcomeStatus, float] = {
    "unknown": 0.0,
    "viral": 0.85,
    "converted": 1.35,
    "flop": -0.65,
}

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def compute_full_text_sha256(full_text: str) -> str:
    """Compute SHA-256 over exact stripped UTF-8 text without altering internal punctuation/newlines."""
    normalized = full_text.replace("\r\n", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compute_evolution_win_score(
    *,
    adopted_count: int = 0,
    rejected_count: int = 0,
    outcome_status: OutcomeStatus = "unknown",
    outlier_multiplier: float = 1.0,
    base_score: float = 1.0,
) -> float:
    """Compute bounded evolution ranking weight `win_score` in `[0.1, 10.0]`."""
    outlier_lift = 0.18 * min(max(0.0, outlier_multiplier - 1.0), 8.0)
    adoption_lift = 0.25 * min(max(0, adopted_count), 16)
    rejection_penalty = 0.30 * min(max(0, rejected_count), 12)
    outcome_delta = _OUTCOME_BONUS.get(outcome_status, 0.0)
    raw = base_score + outlier_lift + adoption_lift - rejection_penalty + outcome_delta
    return round(min(10.0, max(0.1, raw)), 3)


class ParentDocument(BaseModel):
    doc_id: str = Field(..., min_length=2, max_length=96)
    pack_id: str = Field(..., min_length=2, max_length=64)
    category: KnowledgeCategory
    title: str = Field(..., min_length=1, max_length=240)
    full_text: str = Field(..., min_length=1)
    tags: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    structured_meta: dict[str, Any] = Field(default_factory=dict)
    verified: bool = True
    sha256: str = ""
    # Day-1 Evolution Flywheel Fields
    win_score: float = Field(default=1.0, ge=0.0, le=10.0)
    adopted_count: int = Field(default=0, ge=0)
    rejected_count: int = Field(default=0, ge=0)
    outcome_status: OutcomeStatus = "unknown"
    conversion_notes: str = Field(default="", max_length=600)
    outlier_multiplier: float = Field(default=1.0, ge=0.0)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)

    @model_validator(mode="after")
    def _ensure_sha256_and_clean_text(self) -> "ParentDocument":
        cleaned = self.full_text.replace("\r\n", "\n").strip()
        if not cleaned:
            raise ValueError("ParentDocument.full_text must not be empty")
        self.full_text = cleaned
        expected = compute_full_text_sha256(cleaned)
        if not self.sha256:
            self.sha256 = expected
        elif self.sha256 != expected:
            raise ValueError(
                f"ParentDocument SHA-256 mismatch for {self.doc_id}: stored={self.sha256} != computed={expected}"
            )
        return self

    @property
    def char_count(self) -> int:
        return len(self.full_text)


class ParentIngestRequest(BaseModel):
    pack_id: str = Field(default="fde_enterprise", min_length=2, max_length=64)
    category: KnowledgeCategory = "viral_scripts"
    doc_id: str | None = Field(default=None, max_length=96)
    title: str = Field(..., min_length=1, max_length=240)
    full_text: str = Field(..., min_length=1)
    tags: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    structured_meta: dict[str, Any] = Field(default_factory=dict)
    verified: bool = True
    outlier_multiplier: float = Field(default=1.0, ge=0.0)
    outcome_status: OutcomeStatus = "unknown"
    conversion_notes: str = Field(default="", max_length=600)


class ParentFeedbackRequest(BaseModel):
    doc_id: str = Field(..., min_length=2, max_length=96)
    action: Literal["adopt", "reject", "mark_viral", "mark_converted", "mark_flop"] = "adopt"
    conversion_notes: str | None = Field(default=None, max_length=600)
    outlier_multiplier: float | None = Field(default=None, ge=0.0)


class RedlineHit(BaseModel):
    doc_id: str
    pack_id: str
    matched_pattern: str
    severity: Literal["block", "warn"] = "block"
    reason: str


class ParentStore:
    """Physically isolated, zero-truncation Parent Document Store with SHA-256 deduplication."""

    def __init__(self, packs_root: Path) -> None:
        self.packs_root = packs_root
        self.packs_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate_slug(value: str, label: str) -> str:
        cleaned = value.strip()
        if not cleaned or not _SAFE_ID_RE.match(cleaned):
            raise ValueError(f"Invalid {label}: '{value}'")
        return cleaned

    def pack_dir(self, pack_id: str) -> Path:
        safe_pack = self._validate_slug(pack_id, "pack_id")
        return self.packs_root / safe_pack

    def category_dir(self, pack_id: str, category: KnowledgeCategory) -> Path:
        if category not in KNOWLEDGE_CATEGORIES:
            raise ValueError(f"Unsupported category: {category}")
        return self.pack_dir(pack_id) / category

    def doc_path(self, pack_id: str, category: KnowledgeCategory, doc_id: str) -> Path:
        safe_doc = self._validate_slug(doc_id, "doc_id")
        return self.category_dir(pack_id, category) / f"{safe_doc}.json"

    def find_duplicate_by_sha256(
        self,
        pack_id: str,
        category: KnowledgeCategory,
        sha256_hex: str,
    ) -> ParentDocument | None:
        cat_dir = self.category_dir(pack_id, category)
        if not cat_dir.is_dir():
            return None
        for file_path in sorted(cat_dir.glob("*.json")):
            doc = self._read_and_verify_file(file_path)
            if doc.sha256 == sha256_hex:
                return doc
        return None

    @staticmethod
    def _read_and_verify_file(file_path: Path) -> ParentDocument:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        doc = ParentDocument.model_validate(raw)
        # Double-verify 100% untruncated full-text integrity on hydration
        recomputed = compute_full_text_sha256(doc.full_text)
        if recomputed != doc.sha256:
            raise ValueError(f"Hydration integrity check failed for {file_path}")
        return doc

    def put_document(
        self,
        req: ParentIngestRequest | ParentDocument,
        *,
        allow_overwrite: bool = False,
    ) -> tuple[ParentDocument, bool]:
        """Persist a complete ParentDocument without splitting.

        Returns `(doc, created_or_updated)`. If an identical `sha256` already exists in
        `(pack_id, category)` and `allow_overwrite=False`, returns `(existing_doc, False)`.
        """
        if isinstance(req, ParentDocument):
            candidate = req
        else:
            cleaned_text = req.full_text.replace("\r\n", "\n").strip()
            digest = compute_full_text_sha256(cleaned_text)
            if not allow_overwrite:
                existing = self.find_duplicate_by_sha256(req.pack_id, req.category, digest)
                if existing is not None:
                    return existing, False

            cat_prefix = req.category.split("_")[0]
            doc_id = (
                self._validate_slug(req.doc_id, "doc_id")
                if req.doc_id and req.doc_id.strip()
                else f"kb_{cat_prefix}_{digest[:10]}_{uuid4().hex[:4]}"
            )
            now = utc_now_iso()
            initial_win = compute_evolution_win_score(
                outcome_status=req.outcome_status,
                outlier_multiplier=req.outlier_multiplier,
            )
            meta = dict(req.structured_meta)
            meta.setdefault("word_count", len(cleaned_text))
            candidate = ParentDocument(
                doc_id=doc_id,
                pack_id=req.pack_id,
                category=req.category,
                title=req.title.strip(),
                full_text=cleaned_text,
                tags=[t.strip() for t in req.tags if t.strip()],
                metrics=dict(req.metrics),
                structured_meta=meta,
                verified=req.verified,
                sha256=digest,
                win_score=initial_win,
                adopted_count=0,
                rejected_count=0,
                outcome_status=req.outcome_status,
                conversion_notes=req.conversion_notes.strip(),
                outlier_multiplier=req.outlier_multiplier,
                created_at=now,
                updated_at=now,
            )

        if not allow_overwrite:
            dup = self.find_duplicate_by_sha256(
                candidate.pack_id,
                candidate.category,
                candidate.sha256,
            )
            if dup is not None:
                return dup, False

        target_path = self.doc_path(candidate.pack_id, candidate.category, candidate.doc_id)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps(candidate.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return candidate, True

    def get_document(
        self,
        doc_id: str,
        *,
        pack_id: str | None = None,
        category: KnowledgeCategory | None = None,
    ) -> ParentDocument:
        """Hydrate a single ParentDocument by `doc_id` (optionally scoped to `pack_id`/`category`)."""
        safe_doc = self._validate_slug(doc_id, "doc_id")
        if pack_id and category:
            path = self.doc_path(pack_id, category, safe_doc)
            if not path.is_file():
                raise KeyError(f"Parent document not found: {pack_id}/{category}/{safe_doc}")
            return self._read_and_verify_file(path)

        pack_dirs = (
            [self.pack_dir(pack_id)]
            if pack_id
            else sorted(p for p in self.packs_root.iterdir() if p.is_dir())
        )
        categories = (category,) if category else KNOWLEDGE_CATEGORIES
        for p_dir in pack_dirs:
            if not p_dir.is_dir():
                continue
            for cat in categories:
                candidate = p_dir / cat / f"{safe_doc}.json"
                if candidate.is_file():
                    return self._read_and_verify_file(candidate)

        raise KeyError(f"Parent document not found: {safe_doc}")

    def list_documents(
        self,
        pack_id: str,
        *,
        category: KnowledgeCategory | None = None,
    ) -> list[ParentDocument]:
        """List all untruncated ParentDocuments inside a Domain Pack (strictly isolated to `pack_id`)."""
        p_dir = self.pack_dir(pack_id)
        if not p_dir.is_dir():
            return []
        categories = (category,) if category else KNOWLEDGE_CATEGORIES
        docs: list[ParentDocument] = []
        for cat in categories:
            c_dir = p_dir / cat
            if not c_dir.is_dir():
                continue
            for file_path in sorted(c_dir.glob("*.json")):
                docs.append(self._read_and_verify_file(file_path))
        docs.sort(key=lambda d: (-d.win_score, d.doc_id))
        return docs

    def count_by_category(self, pack_id: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        p_dir = self.pack_dir(pack_id)
        for cat in KNOWLEDGE_CATEGORIES:
            c_dir = p_dir / cat
            counts[cat] = len(list(c_dir.glob("*.json"))) if c_dir.is_dir() else 0
        return counts

    def apply_feedback(
        self,
        pack_id: str,
        req: ParentFeedbackRequest,
    ) -> ParentDocument:
        """Apply creator adoption / viral / conversion / flop feedback and update `win_score`."""
        doc = self.get_document(req.doc_id, pack_id=pack_id)
        adopted = doc.adopted_count
        rejected = doc.rejected_count
        outcome: OutcomeStatus = doc.outcome_status

        if req.action == "adopt":
            adopted += 1
        elif req.action == "reject":
            rejected += 1
        elif req.action == "mark_viral":
            adopted += 1
            outcome = "viral"
        elif req.action == "mark_converted":
            adopted += 1
            outcome = "converted"
        elif req.action == "mark_flop":
            rejected += 1
            outcome = "flop"

        outlier = (
            req.outlier_multiplier
            if req.outlier_multiplier is not None
            else doc.outlier_multiplier
        )
        notes = (
            req.conversion_notes.strip()
            if req.conversion_notes is not None
            else doc.conversion_notes
        )
        new_score = compute_evolution_win_score(
            adopted_count=adopted,
            rejected_count=rejected,
            outcome_status=outcome,
            outlier_multiplier=outlier,
        )
        updated = doc.model_copy(
            update={
                "adopted_count": adopted,
                "rejected_count": rejected,
                "outcome_status": outcome,
                "outlier_multiplier": outlier,
                "conversion_notes": notes,
                "win_score": new_score,
                "updated_at": utc_now_iso(),
            }
        )
        target_path = self.doc_path(pack_id, doc.category, doc.doc_id)
        target_path.write_text(
            json.dumps(updated.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return updated

    def scan_risk_blacklist(self, pack_id: str, candidate_text: str) -> list[RedlineHit]:
        """Deterministically scan candidate script/topic text against `risk_blacklist` of `pack_id`."""
        text_low = candidate_text.lower()
        hits: list[RedlineHit] = []
        for doc in self.list_documents(pack_id, category="risk_blacklist"):
            raw_patterns = doc.structured_meta.get("banned_patterns", [])
            patterns: list[str] = (
                [str(p).strip() for p in raw_patterns if str(p).strip()]
                if isinstance(raw_patterns, list)
                else []
            )
            if not patterns and doc.title:
                patterns = [doc.title.strip()]
            sev_raw = str(doc.structured_meta.get("severity", "block")).lower()
            severity: Literal["block", "warn"] = "warn" if sev_raw == "warn" else "block"
            reason = str(
                doc.structured_meta.get("rejection_reason") or doc.full_text[:120]
            ).strip()
            for pat in patterns:
                if pat.lower() in text_low:
                    hits.append(
                        RedlineHit(
                            doc_id=doc.doc_id,
                            pack_id=pack_id,
                            matched_pattern=pat,
                            severity=severity,
                            reason=reason,
                        )
                    )
        return hits
