"""
arc_store/__main__.py

python -m arc_store  실행 진입점

데모 시나리오:
    1. ArcGraph — 노드 생성 + 속성 + 관계 + 저장/로드
    2. _accumulate — ACCUMULATE 단위 산술 검증
    3. ArcPatcher — SemanticPatch → ArcPatch (ACCUMULATE 포함)
    4. EvidenceVault — VaultEntry 저장 + 조회
    5. to_arc_dict() — RelationalMapper 호환 형식 확인
"""

from __future__ import annotations

import sys
import tempfile
import os

from arc_store.store import ArcGraph
from arc_store.patcher import ArcPatcher, _accumulate
from arc_store.vault import EvidenceVault, VaultEntry, make_evidence_id
from arc_store.models import SemanticPatch, EvidenceItem


def _sep(title: str = "") -> None:
    width = 60
    if title:
        pad = (width - len(title) - 2) // 2
        print("─" * pad + f" {title} " + "─" * pad)
    else:
        print("─" * width)


def run_demo() -> None:
    print()
    print("=" * 60)
    print("  arc_store — 데모 실행")
    print("=" * 60)

    # ── 1. ACCUMULATE 산술 검증 ─────────────────────────────
    _sep("1. _accumulate 산술 검증")
    cases = [
        ("8.6B",     "1.2B",  "9.8B"),
        ("86억",     "12억",  "98.0억"),
        ("8.6B",     "500M",  "9.1B"),
        ("no_unit",  "1.2B",  None),
    ]
    all_ok = True
    for old, delta, expected in cases:
        result = _accumulate(old, delta)
        ok = result == expected
        all_ok = all_ok and ok
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {old} + {delta} = {result!r}  (기대: {expected!r})")
    assert all_ok, "ACCUMULATE 산술 검증 실패"

    # ── 2. ArcGraph 생성 + 저장/로드 ───────────────────────
    _sep("2. ArcGraph 저장/로드")
    with tempfile.TemporaryDirectory() as tmp:
        arc_path = os.path.join(tmp, "arc_graph.json")
        g = ArcGraph(arc_path)
        g.upsert_node("Groq", "company")
        g.set_attribute("Groq", "total_funding_accumulated", "8.6B")
        g.set_attribute("Groq", "stage", "Series D")
        g.add_relation("Groq", "funded_in", "2026-Q1",
                       properties={"amount": "1.2B", "currency": "USD"})
        g.save()
        print(f"  저장 경로: {arc_path}")

        # 다시 로드
        g2 = ArcGraph(arc_path)
        g2.load()
        node = g2.get_node("groq")
        assert node is not None, "Groq 노드 로드 실패"
        assert node.attributes["total_funding_accumulated"] == "8.6B"
        assert len(node.relations) == 1
        print(f"  엔티티   : {node.entity} ({node.entity_type})")
        print(f"  속성     : {node.attributes}")
        print(f"  관계     : {node.relations[0].relation_type} → {node.relations[0].target}")
        print("  [PASS] 저장/로드 검증 완료")

        # ── 3. to_arc_dict() RelationalMapper 호환 ─────────
        _sep("3. to_arc_dict()")
        arc_dict = g2.to_arc_dict()
        key = "groq:total_funding_accumulated"
        assert key in arc_dict, f"키 '{key}' 없음"
        print(f"  키: '{key}'")
        print(f"  값: {arc_dict[key]}")
        print("  [PASS] RelationalMapper 호환 형식 확인")

        # ── 4. ArcPatcher ACCUMULATE ────────────────────────
        _sep("4. ArcPatcher ACCUMULATE")
        sem_patches = [
            SemanticPatch(
                arc_key="groq:total_funding_accumulated",
                old_value="8.6B",
                new_value="1.2B",
                source_id=1,
                rationale="Groq Series D 투자 1.2B 추가",
            )
        ]
        vault_ids = {1: "ev_techcrunch_2026-03-01_ab12cd"}
        patcher = ArcPatcher()
        patches = patcher.generate(sem_patches, g2, vault_ids)

        assert len(patches) == 1, f"패치 수 오류: {len(patches)}"
        p = patches[0]
        assert p.action == "ACCUMULATE", f"action 오류: {p.action}"
        assert p.new_value == "9.8B", f"new_value 오류: {p.new_value}"
        print(f"  패치 ID  : {p.patch_id}")
        print(f"  action   : {p.action}")
        print(f"  연산     : {p.old_value} + {p.delta_value} = {p.new_value}")
        print("  [PASS] ACCUMULATE 패치 생성 완료")

        patcher.apply(patches, g2)
        assert g2.get_node("groq").attributes["total_funding_accumulated"] == "9.8B"
        print("  [PASS] ACCUMULATE 패치 적용 완료")

        # ── 5. EvidenceVault ────────────────────────────────
        _sep("5. EvidenceVault")
        vault_path = os.path.join(tmp, "evidence_vault.json")
        vault = EvidenceVault(vault_path)

        ev_id = make_evidence_id("techcrunch.com", "2026-03-01", "Groq raised $1.2B...")
        entry = VaultEntry(
            evidence_id=ev_id,
            source_id=1,
            title="Groq Closes $1.2B Series D",
            url="https://techcrunch.com/groq-series-d",
            source_domain="techcrunch.com",
            published_at="2026-03-01",
            content="Groq raised $1.2B in a Series D funding round...",
            excerpt="Groq raised $1.2B in Series D.",
            card_goal="AI 투자 동향 파악",
            ig_score=0.82, aer_score=0.75, stability_score=0.80,
            trust_score=0.90, goal_relevance=0.85, freshness_score=0.98,
            stored_at="2026-03-02T00:00:00+00:00",
        )
        vault.store(entry)
        vault.save()

        vault2 = EvidenceVault(vault_path)
        vault2.load()
        retrieved = vault2.retrieve(ev_id)
        assert retrieved is not None, "VaultEntry 조회 실패"
        assert retrieved.title == "Groq Closes $1.2B Series D"
        print(f"  evidence_id : {ev_id}")
        print(f"  title       : {retrieved.title}")
        print(f"  ig_score    : {retrieved.ig_score}")
        print(f"  trust_score : {retrieved.trust_score}")
        print("  [PASS] EvidenceVault 저장/로드/조회 완료")

    _sep()
    print("  arc_store 데모 완료")
    print()


if __name__ == "__main__":
    run_demo()
    sys.exit(0)
