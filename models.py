"""
arc_store/models.py

공유 인터페이스 복제본 — 패키지화 대비 로컬 정의

ArcEntry: RelationalMapper 호환 딕셔너리 엔트리 타입 정의
SemanticPatch: RelationalMapper가 생성하는 의미적 변경점

이 파일은 다른 모듈의 models.py와 독립적으로 유지됩니다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TypedDict


class ArcEntry(TypedDict):
    """RelationalMapper 호환 Arc 딕셔너리 엔트리."""

    entity: str
    attribute: str
    value: str
    recorded_at: str


@dataclass
class SemanticPatch:
    """RelationalMapper가 생성하는 의미적 변경점 (로컬 복제본).

    arc_key 형식: "entity_lower:attribute"
    예: "groq:total_funding_accumulated"
    """

    arc_key: str            # "entity:attribute"
    old_value: str          # 기존 Arc 값
    new_value: str          # 새 Evidence에서 확인된 값
    source_id: int          # Evidence 소스 ID (1-indexed)
    rationale: str = ""     # 변경 이유 설명


@dataclass
class EvidenceItem:
    """발췌 증거 아이템 (로컬 복제본)."""

    source_id: int
    title: str
    url: str
    source_domain: str
    excerpt: str
    published_at: Optional[str] = None
    ig_score: float = 0.0
    trust_score: float = 0.0
    aer_score: float = 0.0
    stability_score: float = 0.0
    goal_relevance: float = 0.0
    freshness_score: float = 0.0


@dataclass
class Evidence:
    """원문 증거 소스 (로컬 복제본)."""

    source_id: int
    title: str
    url: str
    source_domain: str
    content: str
    published_at: Optional[str] = None
    ig_score: float = 0.0
    trust_score: float = 0.0
    aer_score: float = 0.0
    stability_score: float = 0.0
    goal_relevance: float = 0.0
    freshness_score: float = 0.0
