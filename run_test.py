"""
arc_store/run_test.py

독립 실행 성능 검증 스크립트.
이 파일 하나만 있어도 모듈을 내려받은 직후 즉시 검증 가능합니다.

실행:
    python run_test.py
"""

from __future__ import annotations

import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_HERE)
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)

from arc_store.store import ArcGraph, ArcNode
from arc_store.patcher import ArcPatcher, ArcPatch, _accumulate, UNIT_SCALE
from arc_store.vault import EvidenceVault, VaultEntry, make_evidence_id
from arc_store.models import SemanticPatch, ArcEntry
from arc_store.config import AppConfig

_PASS = "✅ PASS"
_FAIL = "❌ FAIL"


def _sep(title: str = "") -> None:
    width = 60
    if title:
        pad = (width - len(title) - 2) // 2
        print("─" * pad + f" {title} " + "─" * pad)
    else:
        print("─" * width)


def _check(cond: bool, msg: str) -> bool:
    status = _PASS if cond else _FAIL
    print(f"  {status}  {msg}")
    return cond


# ─────────────────────────────────────────────────────────────
# Test 1: _accumulate 산술 4케이스
# ─────────────────────────────────────────────────────────────

def test_accumulate_arithmetic() -> bool:
    _sep("Test 1: _accumulate 산술 연산 4케이스")
    ok = True

    cases = [
        ("8.6B",    "1.2B",  "9.8B"),    # 단순 합산
        ("86억",    "12억",  "98.0억"),   # 한국어 단위
        ("8.6B",    "500M",  "9.1B"),    # 크로스 단위 (B + M)
        ("no_unit", "1.2B",  None),      # 파싱 실패 → None
    ]

    for old, delta, expected in cases:
        result = _accumulate(old, delta)
        if expected is None:
            ok &= _check(result is None, f"'{old}' + '{delta}' → None (파싱 실패)")
        else:
            ok &= _check(
                result is not None and abs(float(result.rstrip("BbMmKk億万兆억만조")) -
                                           float(expected.rstrip("BbMmKk億万兆억만조"))) < 0.05,
                f"'{old}' + '{delta}' → '{result}' (기대: '{expected}')"
            )

    return ok


# ─────────────────────────────────────────────────────────────
# Test 2: ArcGraph 저장 / 로드 사이클
# ─────────────────────────────────────────────────────────────

def test_arc_graph_save_load() -> bool:
    _sep("Test 2: ArcGraph 저장/로드 사이클")
    ok = True

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        tmp_path = f.name

    try:
        g = ArcGraph(tmp_path)
        g.upsert_node("Groq", "company")
        g.set_attribute("Groq", "total_funding_accumulated", "8.6B")
        g.set_attribute("Groq", "founded_year", "2016")
        g.add_relation("Groq", "competes_with", "Cerebras",
                       properties={"market": "AI inference chips"})
        g.save()

        g2 = ArcGraph(tmp_path)
        g2.load()
        node = g2.get_node("groq")  # 소문자 키 조회

        ok &= _check(node is not None, "get_node('groq') — 대소문자 무관 조회")
        ok &= _check(
            node.attributes.get("total_funding_accumulated") == "8.6B",
            f"속성 복원: total_funding_accumulated = '{node.attributes.get('total_funding_accumulated')}'"
        )
        ok &= _check(
            len(node.relations) == 1 and node.relations[0].relation_type == "competes_with",
            "관계 복원: competes_with"
        )

        # to_arc_dict() RelationalMapper 호환 검증
        arc_dict = g2.to_arc_dict()
        ok &= _check(
            "groq:total_funding_accumulated" in arc_dict,
            "'groq:total_funding_accumulated' in to_arc_dict()"
        )
        entry: ArcEntry = arc_dict["groq:total_funding_accumulated"]
        ok &= _check(entry["value"] == "8.6B", f"ArcEntry.value = '{entry['value']}'")

    finally:
        os.unlink(tmp_path)

    return ok


# ─────────────────────────────────────────────────────────────
# Test 3: ArcPatcher — ACCUMULATE 패치 생성 + 적용
# ─────────────────────────────────────────────────────────────

def test_arc_patcher() -> bool:
    _sep("Test 3: ArcPatcher ACCUMULATE 패치 생성 + 적용")
    ok = True

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        tmp_path = f.name

    try:
        # 기존 Arc 노드 설정
        graph = ArcGraph(tmp_path)
        graph.upsert_node("NVIDIA", "company")
        graph.set_attribute("NVIDIA", "total_investment_accumulated", "7.0B")

        # SemanticPatch 생성 (기존값 7.0B + 증분 10B)
        sp = SemanticPatch(
            arc_key="nvidia:total_investment_accumulated",
            old_value="7.0B",
            new_value="10B",
            source_id=1,
            rationale="2026 Q1 신규 팹 투자 발표",
        )

        patcher = ArcPatcher()
        patches = patcher.generate([sp], graph, vault_ids_by_source={1: "ev_test_001"})

        ok &= _check(len(patches) == 1, f"패치 수 = {len(patches)} (기대: 1)")
        patch: ArcPatch = patches[0]
        ok &= _check(patch.action == "ACCUMULATE", f"action = '{patch.action}' (기대: ACCUMULATE)")
        ok &= _check(patch.delta_value == "10B", f"delta_value = '{patch.delta_value}'")
        ok &= _check(patch.new_value == "17.0B", f"new_value = '{patch.new_value}' (기대: 17.0B)")

        patcher.apply(patches, graph)
        node = graph.get_node("nvidia")
        actual = node.attributes.get("total_investment_accumulated")
        ok &= _check(actual == "17.0B", f"ArcGraph 적용 후: '{actual}' (기대: 17.0B)")

        # CREATE 패치 검증
        sp_new = SemanticPatch(
            arc_key="newcorp:valuation",
            old_value="",
            new_value="5B",
            source_id=2,
            rationale="신규 엔티티 생성",
        )
        patches2 = patcher.generate([sp_new], graph, vault_ids_by_source={})
        ok &= _check(
            len(patches2) == 1 and patches2[0].action == "CREATE",
            f"신규 엔티티 → CREATE action"
        )

    finally:
        os.unlink(tmp_path)

    return ok


# ─────────────────────────────────────────────────────────────
# Test 4: EvidenceVault 저장/로드 + evidence_id 멱등성
# ─────────────────────────────────────────────────────────────

def test_evidence_vault() -> bool:
    _sep("Test 4: EvidenceVault 저장/로드 + evidence_id 멱등성")
    ok = True

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        tmp_path = f.name

    try:
        vault = EvidenceVault(tmp_path)

        content = "NVIDIA raised $10B for new AI semiconductor fab in 2026."
        ev_id = make_evidence_id("techcrunch.com", "2026-03-01", content)
        ev_id2 = make_evidence_id("techcrunch.com", "2026-03-01", content)

        ok &= _check(ev_id == ev_id2, f"동일 content → 동일 ID (멱등성): '{ev_id}'")
        ok &= _check(ev_id.startswith("ev_"), f"ID 접두사 'ev_': '{ev_id}'")

        entry = VaultEntry(
            evidence_id=ev_id, source_id=1,
            title="NVIDIA Invests $10B", url="https://techcrunch.com/nvidia",
            source_domain="techcrunch.com", published_at="2026-03-01",
            content=content, excerpt=content[:80], card_goal="AI 투자 동향",
            ig_score=0.85, aer_score=0.72, stability_score=0.61,
            trust_score=0.90, goal_relevance=0.95, freshness_score=0.98,
            stored_at="2026-03-01T00:00:00+00:00",
        )
        vault.store(entry)
        vault.save()

        vault2 = EvidenceVault(tmp_path)
        vault2.load()
        retrieved = vault2.retrieve(ev_id)

        ok &= _check(retrieved is not None, "저장/로드 후 retrieve() 성공")
        ok &= _check(retrieved.source_id == 1, f"source_id = {retrieved.source_id}")
        ok &= _check(retrieved.ig_score == 0.85, f"ig_score = {retrieved.ig_score}")

        results = vault2.query_by_entity("NVIDIA")
        ok &= _check(len(results) >= 1, f"query_by_entity('NVIDIA') → {len(results)}건")

    finally:
        os.unlink(tmp_path)

    return ok


# ─────────────────────────────────────────────────────────────
# Test 5: 환경 변수 Config
# ─────────────────────────────────────────────────────────────

def test_config() -> bool:
    _sep("Test 5: AppConfig.from_env()")
    ok = True

    cfg = AppConfig.from_env()
    ok &= _check(cfg.arc_store_path.endswith(".json"),
                 f"arc_store_path = '{cfg.arc_store_path}'")
    ok &= _check(cfg.evidence_vault_path.endswith(".json"),
                 f"evidence_vault_path = '{cfg.evidence_vault_path}'")

    os.environ["ARC_STORE_PATH"] = "/tmp/test_arc.json"
    cfg2 = AppConfig.from_env()
    ok &= _check(cfg2.arc_store_path == "/tmp/test_arc.json",
                 f"ARC_STORE_PATH 환경 변수 반영: '{cfg2.arc_store_path}'")
    del os.environ["ARC_STORE_PATH"]

    return ok


# ─────────────────────────────────────────────────────────────
# 메인
# ─────────────────────────────────────────────────────────────

def main() -> None:
    print()
    print("=" * 60)
    print("  arc_store — 성능 검증 테스트")
    print("=" * 60)

    results = [
        test_accumulate_arithmetic(),
        test_arc_graph_save_load(),
        test_arc_patcher(),
        test_evidence_vault(),
        test_config(),
    ]

    _sep()
    passed = sum(results)
    total = len(results)

    if passed == total:
        print(f"  ✅  전체 통과 {passed}/{total}")
    else:
        failed = [i + 1 for i, r in enumerate(results) if not r]
        print(f"  ❌  실패 {total - passed}/{total}  (테스트 {failed})")
        sys.exit(1)


if __name__ == "__main__":
    main()
