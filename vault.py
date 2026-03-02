"""
arc_store/vault.py

EvidenceVault — 원문 Evidence + Perception 점수 영구 보관소 (감사 추적)

evidence_id 형식:
    "ev_{domain_clean[:15]}_{published_at[:10]}_{sha1(content)[:6]}"
    예: "ev_techcrunch_com_2026-03-01_ab12cd"

Zero-Dependency: Python 표준 라이브러리 + 로컬 models.py만 사용합니다.
(src.rem.logic.synthesizer 의존성 제거 — EvidenceItem을 models.py에서 로컬 정의)
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from arc_store.models import EvidenceItem, Evidence

logger = logging.getLogger(__name__)

_DEFAULT_PATH = "./arc/evidence_vault.json"


def make_evidence_id(
    domain: str,
    published_at: Optional[str],
    content: str,
) -> str:
    """재현 가능한 evidence_id를 생성합니다.

    형식: "ev_{domain_clean[:15]}_{date}_{sha1hex[:6]}"
    """
    domain_clean = re.sub(r'[^a-zA-Z0-9가-힣]', '_', domain)[:15].rstrip('_')
    date_str = (published_at or "unknown")[:10]
    hash6 = hashlib.sha1(content.encode('utf-8', errors='replace')).hexdigest()[:6]
    return f"ev_{domain_clean}_{date_str}_{hash6}"


@dataclass
class VaultEntry:
    """EvidenceVault 단일 보관 항목."""

    evidence_id: str
    source_id: int
    title: str
    url: str
    source_domain: str
    published_at: Optional[str]
    content: str            # 원문 전체
    excerpt: str            # 발췌문
    card_goal: str

    # Perception 점수
    ig_score: float
    aer_score: float
    stability_score: float
    trust_score: float
    goal_relevance: float
    freshness_score: float

    stored_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source_id": self.source_id,
            "title": self.title,
            "url": self.url,
            "source_domain": self.source_domain,
            "published_at": self.published_at,
            "content": self.content,
            "excerpt": self.excerpt,
            "card_goal": self.card_goal,
            "ig_score": self.ig_score,
            "aer_score": self.aer_score,
            "stability_score": self.stability_score,
            "trust_score": self.trust_score,
            "goal_relevance": self.goal_relevance,
            "freshness_score": self.freshness_score,
            "stored_at": self.stored_at,
        }


class EvidenceVault:
    """
    원문 증거 + Perception 점수 영구 보관소.

    동일 evidence_id의 항목을 재저장하면 덮어씁니다 (멱등성 보장).
    """

    def __init__(self, path: str = _DEFAULT_PATH) -> None:
        self._path = Path(path)
        self._entries: Dict[str, VaultEntry] = {}

    def store(self, entry: VaultEntry) -> str:
        """VaultEntry를 보관합니다. 동일 evidence_id면 덮어씁니다."""
        self._entries[entry.evidence_id] = entry
        return entry.evidence_id

    def store_from_bundle(
        self,
        evidence_items: List[EvidenceItem],
        evidences: List[Evidence],
        card_goal: str,
    ) -> List[Tuple[int, str]]:
        """EvidenceItem + Evidence 목록을 매칭하여 VaultEntry를 생성하고 보관합니다.

        source_id(1-indexed) → evidences[source_id-1] 인덱스 매칭
        실패 시 title 기반 폴백 매칭

        Returns:
            List of (source_id, evidence_id) 쌍
        """
        stored: List[Tuple[int, str]] = []
        now = datetime.now(timezone.utc).isoformat()

        ev_by_idx: Dict[int, Evidence] = {i + 1: ev for i, ev in enumerate(evidences)}
        ev_by_title: Dict[str, Evidence] = {ev.title: ev for ev in evidences}

        for item in evidence_items:
            raw_ev = ev_by_idx.get(item.source_id) or ev_by_title.get(item.title)

            content = raw_ev.content if raw_ev is not None else item.excerpt
            aer_score = getattr(raw_ev, 'aer_score', item.aer_score) if raw_ev else item.aer_score
            stability = getattr(raw_ev, 'stability_score', item.stability_score) if raw_ev else item.stability_score
            goal_rel = getattr(raw_ev, 'goal_relevance', item.goal_relevance) if raw_ev else item.goal_relevance
            freshness = getattr(raw_ev, 'freshness_score', item.freshness_score) if raw_ev else item.freshness_score

            ev_id = make_evidence_id(
                domain=item.source_domain,
                published_at=item.published_at,
                content=content,
            )
            entry = VaultEntry(
                evidence_id=ev_id,
                source_id=item.source_id,
                title=item.title,
                url=item.url,
                source_domain=item.source_domain,
                published_at=item.published_at,
                content=content,
                excerpt=item.excerpt,
                card_goal=card_goal,
                ig_score=item.ig_score,
                aer_score=aer_score,
                stability_score=stability,
                trust_score=item.trust_score,
                goal_relevance=goal_rel,
                freshness_score=freshness,
                stored_at=now,
            )
            self.store(entry)
            stored.append((item.source_id, ev_id))

        return stored

    def retrieve(self, evidence_id: str) -> Optional[VaultEntry]:
        """evidence_id로 VaultEntry를 조회합니다."""
        return self._entries.get(evidence_id)

    def query_by_entity(self, entity: str, limit: int = 10) -> List[VaultEntry]:
        """entity가 포함된 항목을 최신 순으로 반환합니다."""
        entity_lower = entity.lower()
        matches = [
            e for e in self._entries.values()
            if entity_lower in e.title.lower()
            or entity_lower in e.content[:500].lower()
        ]
        matches.sort(key=lambda e: e.stored_at, reverse=True)
        return matches[:limit]

    def save(self) -> None:
        """VaultEntry를 JSON 파일에 저장합니다."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = {eid: e.to_dict() for eid, e in self._entries.items()}
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("EvidenceVault 저장 완료: %s (%d건)", self._path, len(self._entries))

    def load(self) -> None:
        """JSON 파일에서 VaultEntry를 불러옵니다. 파일 없으면 빈 vault로 시작합니다."""
        if not self._path.exists():
            logger.info("EvidenceVault 파일 없음, 빈 vault로 시작: %s", self._path)
            return
        try:
            raw: Dict[str, Any] = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("EvidenceVault 로드 실패: %s — %s", self._path, exc)
            return

        self._entries = {}
        for eid, d in raw.items():
            self._entries[eid] = VaultEntry(
                evidence_id=d["evidence_id"],
                source_id=d["source_id"],
                title=d["title"],
                url=d["url"],
                source_domain=d["source_domain"],
                published_at=d.get("published_at"),
                content=d["content"],
                excerpt=d["excerpt"],
                card_goal=d.get("card_goal", ""),
                ig_score=d.get("ig_score", 0.0),
                aer_score=d.get("aer_score", 0.0),
                stability_score=d.get("stability_score", 0.0),
                trust_score=d.get("trust_score", 0.0),
                goal_relevance=d.get("goal_relevance", 0.0),
                freshness_score=d.get("freshness_score", 0.0),
                stored_at=d.get("stored_at", ""),
            )
        logger.info("EvidenceVault 로드 완료: %s (%d건)", self._path, len(self._entries))
