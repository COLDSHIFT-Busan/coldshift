"""
API 통합 테스트 — 본선 시연 흐름과 권한 · 안전 · 불변 기록 원칙을 HTTP 로 확인한다.

    S-01 예측 → S-02 승인 · 수정 · 반려 → FE-04 재계산 → S-05 정산 → S-07 해시 대조 → S-06 청약 · 배분 → S-08 관리
"""

from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import demo

WALLET = "PresenterWallet1111111111111111111111111111"
DAY = config.DEMO_DAY.isoformat()
MONTH = config.DEMO_SETTLED_MONTH

TERMINAL = {"X-Role": "terminal"}
OPERATOR = {"X-Role": "operator"}
PUBLIC = {"X-Role": "public"}


def investor(wallet: str = WALLET) -> dict[str, str]:
    return {"X-Role": "investor", "X-Wallet": wallet}


@pytest.fixture
def client() -> TestClient:
    demo.reset(WALLET)
    return TestClient(app)


def _latest_schedule_id(client: TestClient) -> str:
    return client.get("/schedules", params={"date": DAY}, headers=TERMINAL).json()[-1]["schedule_id"]


# ── 권한 ─────────────────────────────────────────────────────────────


def test_역할별_탭(client):
    assert client.get("/me", headers=PUBLIC).json()["tabs"] == ["verify"]
    assert "admin" in client.get("/me", headers=OPERATOR).json()["tabs"]


def test_투자자는_터미널_화면에_접근할_수_없다(client):
    assert client.get(f"/forecasts/{DAY}", headers=investor()).status_code == 403
    assert client.get(f"/forecasts/{DAY}", headers=TERMINAL).status_code == 200


def test_관리자_API는_운영사만(client):
    assert client.get("/admin/audit", headers=TERMINAL).status_code == 403
    assert client.get("/admin/audit", headers=OPERATOR).status_code == 200


# ── S-01 · S-02 ──────────────────────────────────────────────────────


def test_내일_예측과_선박_위치(client):
    f = client.get(f"/forecasts/{DAY}", headers=TERMINAL).json()
    assert f["forecast"]["peak_risk"] is True and len(f["forecast"]["load_curve"]) == 96
    pos = client.get("/vessels/positions", params={"date": DAY}, headers=TERMINAL).json()
    assert len(pos["vessels"]) == 6 and pos["vessels"][0]["route"][-1]["lat"] == pytest.approx(pos["port"]["lat"], abs=1e-3)


def test_순서표_조회와_승인(client):
    sid = _latest_schedule_id(client)
    view = client.get(f"/schedules/{sid}", headers=TERMINAL).json()
    assert view["status"] == "recommended" and len(view["items"]) == 1000 and len(view["baseline_curve"]) == 96

    r = client.post(f"/schedules/{sid}/decision", json={"action": "approve"}, headers=TERMINAL)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    # 이미 처리된 순서표는 다시 결정할 수 없다
    assert client.post(f"/schedules/{sid}/decision", json={"action": "approve"}, headers=TERMINAL).status_code == 409


def test_반려는_사유가_필요하다(client):
    sid = _latest_schedule_id(client)
    assert client.post(f"/schedules/{sid}/decision", json={"action": "reject"}, headers=TERMINAL).status_code == 422
    r = client.post(f"/schedules/{sid}/decision", json={"action": "reject", "comment": "크레인 점검"}, headers=TERMINAL)
    assert r.json()["status"] == "rejected"


def test_안전_제약을_넘는_수정은_거부되고_허용_범위_수정은_새_버전(client):
    sid = _latest_schedule_id(client)
    view = client.get(f"/schedules/{sid}", headers=TERMINAL).json()

    sensitive = next(i for i in view["items"] if i["sensitive"])
    bad = {"action": "modify", "changes": [{"reefer_id": sensitive["reefer_id"],
                                            "plug_slot": sensitive["arrival_slot"] + 4, "precool": False}]}
    r = client.post(f"/schedules/{sid}/decision", json=bad, headers=TERMINAL)
    assert r.status_code == 422 and "허용되지 않는 조정" in r.json()["detail"]

    delayed = next(i for i in view["items"] if i["delay_minutes"] > 0 and not i["precool"])
    ok = {"action": "modify", "changes": [{"reefer_id": delayed["reefer_id"],
                                           "plug_slot": delayed["arrival_slot"], "precool": False}]}
    r = client.post(f"/schedules/{sid}/decision", json=ok, headers=TERMINAL)
    assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["status"] == "approved"
    v2 = client.get(f"/schedules/{r.json()['schedule_id']}", headers=TERMINAL).json()
    assert delayed["reefer_id"] in v2["changed_ids"]


# ── FE-04 재계산 ─────────────────────────────────────────────────────


def test_시연_지연_이벤트는_새_추천_버전을_만들고_알림을_남긴다(client):
    before = _latest_schedule_id(client)
    r = client.post("/demo/events/EV-DELAY-01", headers=TERMINAL).json()
    assert r["supersedes"] == before and r["changed_count"] > 0
    view = client.get(f"/schedules/{r['schedule_id']}", headers=TERMINAL).json()
    assert view["status"] == "recommended" and view["trigger"] == "recalc"
    assert any(i["changed"] for i in view["items"])
    assert client.get(f"/schedules/{before}", headers=TERMINAL).json()["status"] == "superseded"
    kinds = [e["kind"] for e in client.get("/events/recent").json()]
    assert "schedule_recalc" in kinds


# ── S-05 · S-07 ──────────────────────────────────────────────────────


def test_정산_분해와_배분_순서(client):
    s = client.get(f"/settlements/{MONTH}", headers=investor()).json()
    sv, al = s["saving"], s["allocation"]
    assert sv["total_won"] == sv["peak_energy_won"] + sv["shifted_energy_cost_won"] + sv["demand_won"] + sv["dr_won"]
    assert al["gross_won"] == al["opex_won"] + al["operator_won"] + al["investor_won"]
    assert s["status"] == "confirmed"


def test_원본_파일_해시가_기록과_같다(client):
    rec = client.get(f"/records/{MONTH}", headers=PUBLIC).json()
    raw = client.get(rec["original_url"]).content
    assert hashlib.sha256(raw).hexdigest() == rec["original_hash"]


def test_확정된_정산은_다시_확정할_수_없다(client):
    assert client.post(f"/admin/settlements/{MONTH}/confirm", headers=OPERATOR).status_code == 409


def test_tx_서명은_한_번만_붙는다(client):
    sig = "5" * 88
    assert client.post(f"/admin/settlements/{MONTH}/tx", json={"signature": sig}, headers=OPERATOR).status_code == 200
    rec = client.get(f"/records/{MONTH}", headers=PUBLIC).json()
    assert rec["tx_signature"] == sig and "devnet" in rec["explorer_url"]
    assert client.post(f"/admin/settlements/{MONTH}/tx", json={"signature": sig}, headers=OPERATOR).status_code == 409


# ── S-06 ─────────────────────────────────────────────────────────────


def test_본인_확인_전에는_청약이_거절된다(client):
    w = "NewWallet22222222222222222222222222222222222"
    body = {"product_id": "CS-T-DEMO-01", "quantity": 10}
    r = client.post("/subscriptions", json=body, headers=investor(w)).json()
    assert r["status"] == "rejected" and "본인 확인" in r["reason"]

    assert client.post("/kyc/mock", headers=investor(w)).json()["kyc_verified"] is True
    assert client.post("/subscriptions", json=body, headers=investor(w)).json()["status"] == "allocated"


def test_연간_한도_1억원을_넘는_청약은_거절(client):
    # 시연자 지갑은 이미 1,000개(1,000만 원) 보유 → 9,001개(9,001만 원) 추가는 한도 초과
    r = client.post("/subscriptions", json={"product_id": "CS-T-DEMO-01", "quantity": 9001}, headers=investor()).json()
    assert r["status"] == "rejected" and "1억 원" in r["reason"]


def test_동결된_계정은_청약할_수_없다(client):
    client.post(f"/admin/accounts/{WALLET}/freeze", json={"frozen": True}, headers=OPERATOR)
    r = client.post("/subscriptions", json={"product_id": "CS-T-DEMO-01", "quantity": 1}, headers=investor()).json()
    assert r["status"] == "rejected" and "동결" in r["reason"]


def test_시연자_지갑에_지난달_배분이_보인다(client):
    dist = client.get("/distributions", headers=investor()).json()
    assert len(dist) == 1 and dist[0]["month"] == MONTH and dist[0]["tokens_held"] == 1000
    pf = client.get("/portfolio", headers=investor()).json()
    assert pf["tokens"] == 1000 and pf["cumulative_distribution_won"] == dist[0]["amount_won"]
    prod = client.get("/products", headers=investor()).json()[0]
    assert prod["tokens_available"] == config.TOKEN_SUPPLY - 6 * 9000 - 1000


def test_정정_확정은_이전_버전_배분을_대체한다(client):
    before = client.get("/distributions", headers=investor()).json()
    client.post(f"/admin/settlements/{MONTH}/build", headers=OPERATOR)
    assert client.post(f"/admin/settlements/{MONTH}/confirm", headers=OPERATOR).status_code == 200
    after = client.get("/distributions", headers=investor()).json()
    assert len(after) == len(before) == 1 and after[0]["settlement_version"] == 2
    pf = client.get("/portfolio", headers=investor()).json()
    assert pf["cumulative_distribution_won"] == after[0]["amount_won"]


def test_시연_경로_권한(client):
    assert client.post("/demo/events/EV-DELAY-01", headers=PUBLIC).status_code == 403
    assert client.post("/demo/reset", headers=investor()).status_code == 403


# ── 감사 기록 ─────────────────────────────────────────────────────────


def test_결정과_청약이_감사_기록에_남는다(client):
    sid = _latest_schedule_id(client)
    client.post(f"/schedules/{sid}/decision", json={"action": "approve"}, headers=TERMINAL)
    actions = [a["action"] for a in client.get("/admin/audit", headers=OPERATOR).json()]
    assert "schedule.approve" in actions and "subscription.allocated" in actions and "settlement.confirm" in actions


# ── 해시 사슬 · 머클 증명 (강의 03 머클 트리 · 01 해시 사슬 반영) ──────────


def test_정산_원본에_머클_루트와_직전_해시가_들어간다(client):
    import json

    from coldshift_ai.hashing import merkle_root

    rec = client.get(f"/records/{MONTH}").json()
    raw = client.get(rec["original_url"]).content
    original = json.loads(raw)
    assert original["schema"] == "coldshift.settlement.v2"
    # 원본 안의 루트 == 기록 화면 루트 == 일별 입력 해시로 다시 계산한 루트
    hashes = [d["input_hash"] for d in original["baseline"]["daily"]]
    assert original["baseline"]["input_merkle_root"] == rec["baseline_merkle_root"] == merkle_root(hashes)

    # 정정 버전은 직전 버전 원본 해시를 가리킨다
    v1_hash = rec["original_hash"]
    client.post(f"/admin/settlements/{MONTH}/build", headers=OPERATOR)
    v2 = client.get(f"/settlements/{MONTH}", headers=OPERATOR).json()
    assert v2["version"] == 2 and v2["prev_hash"] == v1_hash


def test_하루치_머클_증명으로_루트를_재현한다(client):
    from coldshift_ai.hashing import verify_merkle_proof

    rec = client.get(f"/settlements/{MONTH}", headers=OPERATOR).json()
    day = rec["daily"][13]["date"]
    p = client.get(f"/records/{MONTH}/proof", params={"date": day}).json()
    assert p["leaf"] == rec["baseline_input_hashes"][13] and len(p["proof"]) == 5
    assert verify_merkle_proof(p["leaf"], p["proof"], p["root"])
    assert client.get(f"/records/{MONTH}/proof", params={"date": "1999-01-01"}).status_code == 404


def test_감사_기록_해시_사슬은_변조를_드러낸다(client):
    from app.store import get_store

    v = client.get("/admin/audit/verify", headers=OPERATOR).json()
    assert v["ok"] and v["count"] > 3 and v["broken_at"] is None
    # 가운데 줄 하나를 몰래 고치면 그 줄부터 어긋난다
    store = get_store()
    store.audit[2].actor = "someone-else"
    v = client.get("/admin/audit/verify", headers=OPERATOR).json()
    assert not v["ok"] and v["broken_at"] == 2


def test_확정이_다시_불려도_배분은_한_번만(client):
    from app.services import settlement as st
    from app.store import get_store

    store = get_store()
    rec = store.latest_settlement(MONTH)
    n = len(store.distributions)
    rec.status = "draft"  # 확정 처리가 중간에 끊겨 다시 도는 상황을 흉내
    st.confirm_settlement(store, MONTH, "test")
    assert len(store.distributions) == n


# ── 체인 연동 (tx 서명 대조 · 배포 기록 재적용) ──────────────────────────


def test_tx_서명은_체인_Memo_가_맞아야_붙는다(client, monkeypatch):
    from fastapi import HTTPException

    from app.services import chain, settlement

    rec = client.get(f"/settlements/{MONTH}", headers=OPERATOR).json()
    expected = chain.build_memo(MONTH, rec["version"], rec["original_hash"], rec["baseline_merkle_root"])
    seen = {}

    def fake_verify(sig, memo):
        seen["memo"] = memo
        if sig.startswith("BAD"):
            raise HTTPException(422, "체인 Memo 가 이 정산과 다릅니다")
        return 123

    monkeypatch.setattr(settlement.config, "VERIFY_TX", True)
    monkeypatch.setattr(settlement, "verify_memo_tx", fake_verify)

    bad = client.post(f"/admin/settlements/{MONTH}/tx", json={"signature": "BAD" + "x" * 60}, headers=OPERATOR)
    assert bad.status_code == 422 and seen["memo"] == expected
    assert client.get(f"/records/{MONTH}").json()["tx_signature"] is None

    good = client.post(f"/admin/settlements/{MONTH}/tx", json={"signature": "G" * 64}, headers=OPERATOR)
    assert good.status_code == 200 and good.json()["tx_signature"] == "G" * 64


def test_시연_초기화는_배포_기록의_서명을_지문이_같을_때만_붙인다(client, monkeypatch, tmp_path):
    import json

    from app.services import chain, demo

    rec = client.get(f"/settlements/{MONTH}", headers=OPERATOR).json()
    path = tmp_path / "devnet.json"
    path.write_text(json.dumps({
        "mint": "MintAddr1111111111111111111111111111111111",
        "memos": [
            {"month": MONTH, "version": rec["version"], "original_hash": rec["original_hash"], "signature": "S" * 64, "slot": 1},
            {"month": "2026-10", "version": 1, "original_hash": "0" * 64, "signature": "T" * 64, "slot": 2},
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(chain.config, "CHAIN_FILE", str(path))
    demo.reset()
    assert client.get(f"/records/{MONTH}").json()["tx_signature"] == "S" * 64
    assert client.get("/products", headers=investor()).json()[0]["mint"].startswith("MintAddr")

    # 지문이 다르면 붙이지 않는다
    data = json.loads(path.read_text(encoding="utf-8"))
    data["memos"][0]["original_hash"] = "f" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    demo.reset()
    assert client.get(f"/records/{MONTH}").json()["tx_signature"] is None


def _b58encode(b: bytes) -> str:
    from app.services.chain import _B58
    n = int.from_bytes(b, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\x00"))) + out


def _fake_tx(signer: str, memo: str, program: str = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr") -> dict:
    """getTransaction(encoding=json) 모양의 가짜 응답 — 서명자 1명 + 명령 1개"""
    return {"slot": 7, "meta": {"err": None, "logMessages": []},
            "transaction": {"message": {"header": {"numRequiredSignatures": 1},
                                        "accountKeys": [signer, program],
                                        "instructions": [{"programIdIndex": 1, "accounts": [0],
                                                          "data": _b58encode(memo.encode())}]}}}


def test_체인_대조는_운영자_서명과_Memo_명령을_본다(monkeypatch):
    from fastapi import HTTPException

    from app.services import chain

    memo = "coldshift:settlement:2026-11:v1:" + "a" * 64 + ":" + "b" * 64
    monkeypatch.setattr(chain.config, "OPERATOR_PUBKEY", "OPERATOR1")

    monkeypatch.setattr(chain, "_rpc", lambda m, p: {"result": _fake_tx("OPERATOR1", memo)})
    assert chain.verify_memo_tx("sig", memo) == 7

    # 같은 본문이라도 다른 사람이 보낸 것은 거절
    monkeypatch.setattr(chain, "_rpc", lambda m, p: {"result": _fake_tx("ATTACKER", memo)})
    with pytest.raises(HTTPException) as e:
        chain.verify_memo_tx("sig", memo)
    assert "운영자" in e.value.detail

    # Memo 프로그램이 아닌 명령의 데이터는 본문으로 인정하지 않음
    monkeypatch.setattr(chain, "_rpc", lambda m, p: {"result": _fake_tx("OPERATOR1", memo, program="Fake111")})
    with pytest.raises(HTTPException):
        chain.verify_memo_tx("sig", memo)
