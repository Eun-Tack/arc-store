"""
arc_store/config.py

환경 변수 기반 설정 — 파일 경로 등 환경별 설정을 코드에 직접 기재하지 않습니다.

사용 가능한 환경 변수:
    ARC_STORE_PATH         : ArcGraph JSON 저장 경로 (기본 ./arc/arc_graph.json)
    EVIDENCE_VAULT_PATH    : EvidenceVault JSON 저장 경로 (기본 ./arc/evidence_vault.json)

.env 파일 사용 예시:
    ARC_STORE_PATH=/data/prod/arc_graph.json
    EVIDENCE_VAULT_PATH=/data/prod/evidence_vault.json
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AppConfig:
    """arc_store 전역 설정. 환경 변수에서 읽거나 기본값을 사용합니다."""

    arc_store_path:       str  # ArcGraph JSON 파일 경로
    evidence_vault_path:  str  # EvidenceVault JSON 파일 경로

    @classmethod
    def from_env(cls) -> "AppConfig":
        """환경 변수에서 설정을 읽습니다. 미설정 변수는 기본값을 사용합니다."""
        return cls(
            arc_store_path=os.environ.get(
                "ARC_STORE_PATH", "./arc/arc_graph.json"
            ),
            evidence_vault_path=os.environ.get(
                "EVIDENCE_VAULT_PATH", "./arc/evidence_vault.json"
            ),
        )


# 기본 설정 (모듈 임포트 시 바로 사용 가능)
DEFAULT_CONFIG = AppConfig.from_env()
