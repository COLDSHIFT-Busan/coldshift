"""
가상 터미널 시나리오를 JSON 파일로 내보낸다.

사용
    cd be
    python -m scripts.generate_seed                 # 기본: 2026-12-10
    python -m scripts.generate_seed --date 2026-12-11 --seed 7

출력
    be/data/seed/scenario_<날짜>.json

FE 는 이 파일을 목업 데이터로, AI 는 노트북 · 테스트 입력으로 쓴다.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from app.sim import DEFAULT_SEED, build_scenario

# 시연 기준 날짜 — 발표 화면의 ‘내일’
DEFAULT_DAY = date(2026, 12, 10)

OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "seed"


def main() -> None:
    parser = argparse.ArgumentParser(description="가상 터미널 시나리오 JSON 생성")
    parser.add_argument("--date", type=date.fromisoformat, default=DEFAULT_DAY, help="대상 날짜 YYYY-MM-DD")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="난수 시드")
    args = parser.parse_args()

    # Windows 콘솔(cp949)에서 한글 출력이 깨지지 않게 UTF-8 로 맞춘다
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    scenario = build_scenario(args.date, args.seed)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"scenario_{args.date.isoformat()}.json"
    out.write_text(scenario.model_dump_json(indent=2), encoding="utf-8")

    print(f"저장: {out}")
    print(f"  선박 {len(scenario.vessels)}척 · 냉동 컨테이너 {len(scenario.reefers)}대 · 트랙터 {len(scenario.trucks)}대")


if __name__ == "__main__":
    main()
