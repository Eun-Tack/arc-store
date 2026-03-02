"""
arc_store/store.py

ArcGraph — EAV(Entity-Attribute-Value) + 그래프 관계 기반 영구 지식 저장소

Zero-Dependency: Python 표준 라이브러리 + 로컬 models.py만 사용합니다.
(src.rem.logic.relational_mapper 의존성 제거 — ArcEntry를 models.py에서 로컬 정의)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from arc_store.models import ArcEntry

logger = logging.getLogger(__name__)

_DEFAULT_PATH = "./arc/arc_graph.json"


@dataclass
class ArcRelation:
    """두 엔티티 사이의 방향성 그래프 엣지."""

    relation_type: str
    target: str
    properties: Dict[str, Any]
    evidence_ids: List[str]
    recorded_at: str


@dataclass
class ArcNode:
    """단일 엔티티 노드 — EAV 속성 + 아웃고잉 관계 목록."""

    entity: str
    entity_type: str
    attributes: Dict[str, Any]
    relations: List[ArcRelation]
    created_at: str
    updated_at: str


class ArcGraph:
    """
    EAV + 그래프 관계 JSON 기반 영구 지식 저장소.

    노드 키는 항상 entity.strip().lower()로 정규화됩니다.

    사용 예시:
        graph = ArcGraph()
        graph.load()
        graph.upsert_node("Groq", "company")
        graph.set_attribute("Groq", "total_funding_accumulated", "8.6B")
        arc_dict = graph.to_arc_dict()
        graph.save()
    """

    def __init__(self, path: str = _DEFAULT_PATH) -> None:
        self._path = Path(path)
        self._nodes: Dict[str, ArcNode] = {}

    def get_node(self, entity: str) -> Optional[ArcNode]:
        """엔티티 노드를 반환합니다. 없으면 None. (대소문자 무시)"""
        return self._nodes.get(entity.strip().lower())

    def upsert_node(self, entity: str, entity_type: str = "unknown") -> ArcNode:
        """엔티티 노드가 없으면 생성하고, 있으면 기존 노드를 반환합니다."""
        key = entity.strip().lower()
        if key not in self._nodes:
            now = datetime.now(timezone.utc).isoformat()
            self._nodes[key] = ArcNode(
                entity=entity.strip(),
                entity_type=entity_type,
                attributes={},
                relations=[],
                created_at=now,
                updated_at=now,
            )
        return self._nodes[key]

    def set_attribute(self, entity: str, attribute: str, value: Any) -> None:
        """엔티티 속성을 설정합니다. 노드가 없으면 자동 생성합니다."""
        node = self.upsert_node(entity)
        node.attributes[attribute] = value
        node.updated_at = datetime.now(timezone.utc).isoformat()

    def add_relation(
        self,
        from_entity: str,
        relation_type: str,
        target: str,
        properties: Optional[Dict[str, Any]] = None,
        evidence_ids: Optional[List[str]] = None,
    ) -> None:
        """엔티티 간 방향성 관계를 추가합니다. 동일 (relation_type, target)은 덮어씁니다."""
        node = self.upsert_node(from_entity)
        now = datetime.now(timezone.utc).isoformat()
        node.relations = [
            r for r in node.relations
            if not (r.relation_type == relation_type and r.target == target)
        ]
        node.relations.append(ArcRelation(
            relation_type=relation_type,
            target=target,
            properties=properties or {},
            evidence_ids=evidence_ids or [],
            recorded_at=now,
        ))
        node.updated_at = now

    def to_arc_dict(self) -> Dict[str, ArcEntry]:
        """RelationalMapper.analyze(arc=...) 에 전달할 수 있는 형태로 변환합니다.

        키 형식: "entity_lower:attribute"
        """
        result: Dict[str, ArcEntry] = {}
        for node in self._nodes.values():
            for attr, val in node.attributes.items():
                key = f"{node.entity.strip().lower()}:{attr}"
                result[key] = {
                    "entity": node.entity,
                    "attribute": attr,
                    "value": str(val),
                    "recorded_at": node.updated_at,
                }
        return result

    def save(self) -> None:
        """현재 그래프를 JSON 파일에 저장합니다. 디렉토리가 없으면 자동 생성합니다."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data: Dict[str, Any] = {}
        for key, node in self._nodes.items():
            data[key] = {
                "entity": node.entity,
                "entity_type": node.entity_type,
                "attributes": node.attributes,
                "relations": [
                    {
                        "relation_type": r.relation_type,
                        "target": r.target,
                        "properties": r.properties,
                        "evidence_ids": r.evidence_ids,
                        "recorded_at": r.recorded_at,
                    }
                    for r in node.relations
                ],
                "created_at": node.created_at,
                "updated_at": node.updated_at,
            }
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("ArcGraph 저장 완료: %s (%d 노드)", self._path, len(self._nodes))

    def load(self) -> None:
        """JSON 파일에서 그래프를 불러옵니다. 파일 없으면 빈 그래프로 시작합니다."""
        if not self._path.exists():
            logger.info("ArcGraph 파일 없음, 빈 그래프로 시작: %s", self._path)
            return
        try:
            raw: Dict[str, Any] = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("ArcGraph 로드 실패, 빈 그래프로 초기화: %s — %s", self._path, exc)
            return

        self._nodes = {}
        for key, nd in raw.items():
            relations = [
                ArcRelation(
                    relation_type=r["relation_type"],
                    target=r["target"],
                    properties=r.get("properties", {}),
                    evidence_ids=r.get("evidence_ids", []),
                    recorded_at=r.get("recorded_at", ""),
                )
                for r in nd.get("relations", [])
            ]
            self._nodes[key] = ArcNode(
                entity=nd["entity"],
                entity_type=nd.get("entity_type", "unknown"),
                attributes=nd.get("attributes", {}),
                relations=relations,
                created_at=nd.get("created_at", ""),
                updated_at=nd.get("updated_at", ""),
            )
        logger.info("ArcGraph 로드 완료: %s (%d 노드)", self._path, len(self._nodes))
