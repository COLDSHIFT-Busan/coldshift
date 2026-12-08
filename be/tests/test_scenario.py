"""
가상 터미널(BE-02) 테스트 — 재현성 · 데이터 일관성 · 시연 의도(피크 집중)를 확인한다.
"""

from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.sim import build_scenario
from coldshift_ai.hashing import sha256_hex

DAY = date(2026, 12, 10)


def test_같은_날짜_같은_시드면_같은_시나리오():
    assert sha256_hex(build_scenario(DAY)) == sha256_hex(build_scenario(DAY))


def test_시드가_다르면_컨테이너_구성이_달라진다():
    assert sha256_hex(build_scenario(DAY, seed=1)) != sha256_hex(build_scenario(DAY, seed=2))


def test_선박별_컨테이너_수가_일치():
    s = build_scenario(DAY)
    for v in s.vessels:
        assert sum(r.vessel_id == v.vessel_id for r in s.reefers) == v.reefer_count


def test_컨테이너_ID는_중복되지_않는다():
    s = build_scenario(DAY)
    ids = [r.reefer_id for r in s.reefers]
    assert len(ids) == len(set(ids))


def test_내릴_컨테이너는_플러그_수를_넘지_않는다():
    s = build_scenario(DAY)
    assert len(s.reefers) <= s.terminal.plug_count


def test_피크_전후_16_20시에_접안이_몰려_있다():
    # 시연 1장면(19시 피크 위험)이 나오려면 절반 이상이 이 구간에 들어와야 한다
    s = build_scenario(DAY)
    late = [v for v in s.vessels if 16 <= v.schedule_eta.hour < 20]
    assert len(late) >= 3


def test_기온은_24점_정시():
    s = build_scenario(DAY)
    assert [w.at.hour for w in s.weather] == list(range(24))


def test_요금표는_가정값으로_표시된다():
    assert build_scenario(DAY).tariff.assumed is True


def test_API_시나리오_조회():
    client = TestClient(app)
    res = client.get(f"/dev/scenario/{DAY.isoformat()}")
    assert res.status_code == 200
    body = res.json()
    assert body["date"] == "2026-12-10"
    assert len(body["base_load_kw"]) == 96
