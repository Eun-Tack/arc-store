# arc-store

**Zero-dependency** EAV+graph knowledge store with ACCUMULATE arithmetic patching and evidence vault.

> Python 표준 라이브러리만 사용합니다. 외부 패키지 의존성 없음.

---

## 핵심 기능

### 1. ArcGraph — EAV + 그래프 관계 저장소

Entity-Attribute-Value 패턴으로 지식을 저장하고, 엔티티 간 방향성 관계(그래프 엣지)를 유지합니다.

```
arc_dict key 형식: "entity_lower:attribute"
예: "groq:total_funding_accumulated" → {entity, attribute, value, recorded_at}
```

### 2. ArcPatcher — ACCUMULATE 산술 연산

속성명에 `accumulated / total / cumulative / 누적 / 합계`가 포함되면 덧셈 연산을 수행합니다.

```
"8.6B"  + "1.2B"  → "9.8B"    (단순 합산)
"86억"  + "12억"  → "98.0억"  (한국어 단위)
"8.6B"  + "500M"  → "9.1B"   (크로스 단위: B + M)
"no_unit" + "1.2B" → None     (파싱 실패 → UPDATE 폴백)
```

단위 스케일 테이블:

| 단위 | 스케일 |
|------|--------|
| B / billion  | 10⁹  |
| M / million  | 10⁶  |
| K / thousand | 10³  |
| 조 | 10¹²  |
| 억 | 10⁸   |
| 만 | 10⁴   |

### 3. EvidenceVault — 원문 감사 추적

```
evidence_id = "ev_{domain[:15]}_{published_at[:10]}_{sha1(content)[:6]}"
예: "ev_techcrunch_com_2026-03-01_ab12cd"
```
재현 가능(reproducible)하므로 동일 URL + 날짜 + 내용은 항상 같은 ID를 생성합니다.

환경 변수 오버라이드:
```bash
export ARC_STORE_PATH=./data/arc_graph.json
export EVIDENCE_VAULT_PATH=./data/evidence_vault.json
```

---

## 설치

```bash
pip install -e /path/to/arc_store/
# 또는
cd arc_store/
pip install -e .
```

## 빠른 시작

```python
from arc_store.store import ArcGraph
from arc_store.patcher import ArcPatcher, ArcPatch
from arc_store.vault import EvidenceVault, VaultEntry, make_evidence_id
from arc_store.models import SemanticPatch

# ── ArcGraph 기본 사용 ──
graph = ArcGraph("./arc/my_graph.json")
graph.load()   # 파일 없으면 빈 그래프
graph.upsert_node("Groq", "company")
graph.set_attribute("Groq", "total_funding_accumulated", "8.6B")
graph.add_relation("Groq", "competes_with", "Cerebras", properties={"since": "2024"})
arc_dict = graph.to_arc_dict()
# → {"groq:total_funding_accumulated": {entity, attribute, value, recorded_at}}
graph.save()

# ── ACCUMULATE 패치 ──
patcher = ArcPatcher()
semantic_patches = [
    SemanticPatch(
        arc_key="groq:total_funding_accumulated",
        old_value="8.6B",
        new_value="1.2B",   # 이번 라운드 증가분
        source_id=1,
        rationale="Series E 완료",
    )
]
arc_patches = patcher.generate(semantic_patches, graph, vault_ids_by_source={1: "ev_123"})
patcher.apply(arc_patches, graph)
# → graph.get_node("groq").attributes["total_funding_accumulated"] == "9.8B"

# ── EvidenceVault 저장 ──
vault = EvidenceVault("./arc/vault.json")
ev_id = make_evidence_id("techcrunch.com", "2026-03-01", "Groq raised $1.2B...")
entry = VaultEntry(
    evidence_id=ev_id, source_id=1, title="Groq Raises $1.2B",
    url="https://techcrunch.com/groq", source_domain="techcrunch.com",
    published_at="2026-03-01", content="Groq raised $1.2B in Series E...",
    excerpt="Groq raised $1.2B...", card_goal="AI 투자 동향",
    ig_score=0.85, aer_score=0.72, stability_score=0.61,
    trust_score=0.90, goal_relevance=0.95, freshness_score=0.98,
    stored_at="2026-03-01T00:00:00+00:00",
)
vault.store(entry)
vault.save()
```

---

## 입출력 스키마

### `ArcNode` (store.py)

```python
@dataclass
class ArcNode:
    entity:       str              # 원본 케이싱 ("Groq")
    entity_type:  str              # "company" | "person" | "product" | "unknown"
    attributes:   Dict[str, Any]   # EAV: {"total_funding_accumulated": "9.8B"}
    relations:    List[ArcRelation]
    created_at:   str              # UTC ISO 8601
    updated_at:   str
```

### `ArcRelation` (store.py)

```python
@dataclass
class ArcRelation:
    relation_type:  str              # "funded_in", "competes_with", ...
    target:         str              # 대상 엔티티
    properties:     Dict[str, Any]   # {"amount": "1.2B"}
    evidence_ids:   List[str]
    recorded_at:    str
```

### `ArcPatch` (patcher.py)

```python
@dataclass
class ArcPatch:
    patch_id:       str              # "patch_2026_03_01_001"
    target_entity:  str
    action:         str              # "CREATE" | "UPDATE" | "ACCUMULATE"
    attribute:      str
    old_value:      Optional[str]    # CREATE 시 None
    new_value:      str              # ACCUMULATE이면 합산된 최종값
    delta_value:    Optional[str]    # ACCUMULATE 전용 증분값
    evidence_ids:   List[str]
    created_at:     str
    rationale:      str
```

### `VaultEntry` (vault.py)

```python
@dataclass
class VaultEntry:
    evidence_id:      str            # "ev_{domain}_{date}_{sha1[:6]}"
    source_id:        int
    title:            str
    url:              str
    source_domain:    str
    published_at:     Optional[str]
    content:          str            # 원문 전체
    excerpt:          str            # 발췌문
    card_goal:        str
    ig_score:         float
    aer_score:        float
    stability_score:  float
    trust_score:      float
    goal_relevance:   float
    freshness_score:  float
    stored_at:        str
```

### `SemanticPatch` (models.py)

```python
@dataclass
class SemanticPatch:
    arc_key:    str   # "entity:attribute" (예: "groq:total_funding_accumulated")
    old_value:  str
    new_value:  str
    source_id:  int
    rationale:  str = ""
```

---

## 디렉토리 구조

```
arc_store/
├── __init__.py       # 공개 API 재내보내기
├── __main__.py       # python -m arc_store 데모
├── config.py         # 환경 변수 기반 설정
├── models.py         # 공유 데이터 모델 + ArcEntry TypedDict
├── store.py          # ArcGraph, ArcNode, ArcRelation
├── patcher.py        # ArcPatcher, ArcPatch, _accumulate
├── vault.py          # EvidenceVault, VaultEntry, make_evidence_id
├── pyproject.toml
├── README.md
└── run_test.py       # 독립 실행 성능 검증 스크립트
```

---

## 데모 실행

```bash
python -m arc_store    # 전체 기능 데모 (ACCUMULATE 4케이스 포함)
python run_test.py     # 성능 검증 테스트
```

## 런타임 데이터

`arc/` 디렉토리에 JSON 파일이 자동 생성됩니다 (`.gitignore`에 포함됨):
- `arc/arc_graph.json` — ArcGraph 영구 저장소
- `arc/evidence_vault.json` — EvidenceVault 영구 저장소

## 라이선스

MIT
