"""
arc_store/patcher.py

ArcPatcher — SemanticPatch → ArcPatch 변환 + ArcGraph 적용

ACCUMULATE 산술 연산:
    "8.6B" + "1.2B" = "9.8B"
    "86억" + "12억" = "98.0억"
    "8.6B" + "500M" = "9.1B"  (크로스 단위)

Zero-Dependency: Python 표준 라이브러리 + 로컬 모듈만 사용합니다.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, FrozenSet, List, Optional, Tuple

from arc_store.store import ArcGraph
from arc_store.models import SemanticPatch

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# 단위 스케일 테이블
# ─────────────────────────────────────────────────────────────

UNIT_SCALE: Dict[str, float] = {
    "b":        1_000_000_000.0,
    "billion":  1_000_000_000.0,
    "m":        1_000_000.0,
    "million":  1_000_000.0,
    "k":        1_000.0,
    "thousand": 1_000.0,
    "조":        1_000_000_000_000.0,
    "억":        100_000_000.0,
    "만":        10_000.0,
}

_VALUE_UNIT_RE = re.compile(
    r'([+-]?\d[\d,\.]*)\s*'
    r'(billion|million|thousand|조|억|만|[bBmMkK])\b',
    re.IGNORECASE,
)

_ACCUMULATE_KEYWORDS: FrozenSet[str] = frozenset({
    "accumulated", "total", "cumulative", "누적", "합계",
})

_PATCH_ID_COUNTERS: Dict[str, int] = {}


# ─────────────────────────────────────────────────────────────
# 내부 헬퍼
# ─────────────────────────────────────────────────────────────

def _next_patch_id() -> str:
    date_str = datetime.now(timezone.utc).strftime("%Y_%m_%d")
    _PATCH_ID_COUNTERS[date_str] = _PATCH_ID_COUNTERS.get(date_str, 0) + 1
    return f"patch_{date_str}_{_PATCH_ID_COUNTERS[date_str]:03d}"


def _is_accumulate_attr(attribute: str) -> bool:
    attr_lower = attribute.lower()
    return any(kw in attr_lower for kw in _ACCUMULATE_KEYWORDS)


def _parse_value_unit(text: str) -> Optional[Tuple[float, str, str]]:
    """(숫자, 단위_소문자, 단위_원본) 파싱. 실패 시 None 반환."""
    m = _VALUE_UNIT_RE.search(text)
    if not m:
        return None
    num_str = m.group(1).replace(',', '').replace('，', '').replace('+', '')
    unit_raw = m.group(2)
    try:
        num = abs(float(num_str))
    except ValueError:
        return None
    return num, unit_raw.lower(), unit_raw


def _accumulate(old_value: str, delta_value: str) -> Optional[str]:
    """ACCUMULATE 산술: old_value + delta_value → 결과 문자열.

    Examples:
        "8.6B" + "1.2B" → "9.8B"
        "86억" + "12억" → "98.0억"
        "8.6B" + "500M" → "9.1B"
        "no_unit" + "1.2B" → None

    Returns:
        포맷된 결과 문자열, 파싱 실패 시 None
    """
    old_parsed = _parse_value_unit(old_value)
    delta_parsed = _parse_value_unit(delta_value)
    if old_parsed is None or delta_parsed is None:
        return None

    old_num, old_unit_lower, old_unit_raw = old_parsed
    delta_num, delta_unit_lower, _ = delta_parsed

    old_scale = UNIT_SCALE.get(old_unit_lower)
    delta_scale = UNIT_SCALE.get(delta_unit_lower)
    if old_scale is None or delta_scale is None:
        return None

    result_base = old_num * old_scale + delta_num * delta_scale
    result_in_old_unit = result_base / old_scale
    return f"{result_in_old_unit:.1f}{old_unit_raw}"


# ─────────────────────────────────────────────────────────────
# 데이터 클래스
# ─────────────────────────────────────────────────────────────

@dataclass
class ArcPatch:
    """Arc 그래프에 적용할 단일 패치.

    action:
        "CREATE"     — 새 엔티티 + 속성 생성 (old_value=None)
        "UPDATE"     — 기존 값을 새 값으로 단순 교체
        "ACCUMULATE" — 산술 합산 (old_value + delta_value = new_value)
    """

    patch_id: str
    target_entity: str
    action: str                  # "CREATE" | "UPDATE" | "ACCUMULATE"
    attribute: str
    old_value: Optional[str]
    new_value: str
    delta_value: Optional[str]   # ACCUMULATE 전용 증분값
    evidence_ids: List[str]
    created_at: str
    rationale: str

    def to_dict(self) -> dict:
        return {
            "patch_id": self.patch_id,
            "target_entity": self.target_entity,
            "action": self.action,
            "attribute": self.attribute,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "delta_value": self.delta_value,
            "evidence_ids": self.evidence_ids,
            "created_at": self.created_at,
            "rationale": self.rationale,
        }


# ─────────────────────────────────────────────────────────────
# ArcPatcher
# ─────────────────────────────────────────────────────────────

class ArcPatcher:
    """
    SemanticPatch 목록 → ArcPatch 목록 변환 + ArcGraph 적용.

    사용 예시:
        patcher = ArcPatcher()
        patches = patcher.generate(semantic_patches, arc_graph, vault_ids_by_source)
        patcher.apply(patches, arc_graph)
        arc_graph.save()
    """

    def generate(
        self,
        semantic_patches: List[SemanticPatch],
        arc_graph: ArcGraph,
        vault_ids_by_source: Dict[int, str],
    ) -> List[ArcPatch]:
        """SemanticPatch 목록을 ArcPatch 목록으로 변환합니다.

        변환 규칙:
            1. arc_key = "entity:attribute" 파싱
            2. 엔티티가 ArcGraph에 없음 → CREATE
            3. 속성 이름에 ACCUMULATE 키워드 포함 → ACCUMULATE (실패 시 UPDATE 폴백)
            4. 그 외 → UPDATE
        """
        arc_patches: List[ArcPatch] = []
        now = datetime.now(timezone.utc).isoformat()

        for sp in semantic_patches:
            parts = sp.arc_key.split(":", 1)
            if len(parts) != 2:
                logger.warning("arc_key 파싱 실패: '%s'", sp.arc_key)
                continue

            entity_key, attribute = parts[0], parts[1]
            evidence_id = vault_ids_by_source.get(sp.source_id, "")
            evidence_ids = [evidence_id] if evidence_id else []
            existing_node = arc_graph.get_node(entity_key)

            if existing_node is None:
                arc_patches.append(ArcPatch(
                    patch_id=_next_patch_id(),
                    target_entity=entity_key,
                    action="CREATE",
                    attribute=attribute,
                    old_value=None,
                    new_value=sp.new_value,
                    delta_value=None,
                    evidence_ids=evidence_ids,
                    created_at=now,
                    rationale=f"신규 엔티티 '{entity_key}' 생성: {attribute}={sp.new_value}",
                ))

            elif _is_accumulate_attr(attribute):
                computed = _accumulate(sp.old_value, sp.new_value)
                if computed is not None:
                    arc_patches.append(ArcPatch(
                        patch_id=_next_patch_id(),
                        target_entity=existing_node.entity,
                        action="ACCUMULATE",
                        attribute=attribute,
                        old_value=sp.old_value,
                        new_value=computed,
                        delta_value=sp.new_value,
                        evidence_ids=evidence_ids,
                        created_at=now,
                        rationale=(
                            f"누적 연산: {attribute} {sp.old_value} + {sp.new_value} = {computed}"
                        ),
                    ))
                    logger.info(
                        "ACCUMULATE: %s.%s  %s + %s = %s",
                        existing_node.entity, attribute, sp.old_value, sp.new_value, computed,
                    )
                else:
                    logger.warning("ACCUMULATE 파싱 실패, UPDATE 폴백: '%s' + '%s'",
                                   sp.old_value, sp.new_value)
                    arc_patches.append(ArcPatch(
                        patch_id=_next_patch_id(),
                        target_entity=existing_node.entity,
                        action="UPDATE",
                        attribute=attribute,
                        old_value=sp.old_value,
                        new_value=sp.new_value,
                        delta_value=None,
                        evidence_ids=evidence_ids,
                        created_at=now,
                        rationale=f"ACCUMULATE 파싱 실패 → UPDATE 폴백",
                    ))
            else:
                arc_patches.append(ArcPatch(
                    patch_id=_next_patch_id(),
                    target_entity=existing_node.entity,
                    action="UPDATE",
                    attribute=attribute,
                    old_value=sp.old_value,
                    new_value=sp.new_value,
                    delta_value=None,
                    evidence_ids=evidence_ids,
                    created_at=now,
                    rationale=f"값 업데이트: {attribute}: {sp.old_value} → {sp.new_value}",
                ))

        logger.info(
            "ArcPatcher.generate 완료: %d건 (CREATE=%d UPDATE=%d ACCUMULATE=%d)",
            len(arc_patches),
            sum(1 for p in arc_patches if p.action == "CREATE"),
            sum(1 for p in arc_patches if p.action == "UPDATE"),
            sum(1 for p in arc_patches if p.action == "ACCUMULATE"),
        )
        return arc_patches

    def apply(self, arc_patches: List[ArcPatch], arc_graph: ArcGraph) -> None:
        """ArcPatch 목록을 ArcGraph에 적용합니다."""
        for patch in arc_patches:
            if patch.action == "CREATE":
                arc_graph.upsert_node(patch.target_entity, entity_type="unknown")
                arc_graph.set_attribute(patch.target_entity, patch.attribute, patch.new_value)
            elif patch.action in ("UPDATE", "ACCUMULATE"):
                arc_graph.set_attribute(patch.target_entity, patch.attribute, patch.new_value)
            else:
                logger.warning("알 수 없는 ArcPatch action: '%s'", patch.action)
