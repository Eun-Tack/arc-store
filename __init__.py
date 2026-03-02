"""
arc_store — Arc 지식 그래프 영구 저장소

Zero-Dependency 독립 모듈: 다른 rem 패키지를 import하지 않습니다.

제공 기능:
    ArcGraph    — EAV + 그래프 관계 JSON 저장소
    ArcPatcher  — SemanticPatch → ArcPatch 변환 + ACCUMULATE 산술 연산
    EvidenceVault — 원문 + 지각 점수 감사 추적 저장소

실행 예:
    python -m arc_store
"""

from arc_store.store import ArcGraph, ArcNode, ArcRelation
from arc_store.patcher import ArcPatcher, ArcPatch, _accumulate, UNIT_SCALE
from arc_store.vault import EvidenceVault, VaultEntry

__all__ = [
    "ArcGraph",
    "ArcNode",
    "ArcRelation",
    "ArcPatcher",
    "ArcPatch",
    "_accumulate",
    "UNIT_SCALE",
    "EvidenceVault",
    "VaultEntry",
]
