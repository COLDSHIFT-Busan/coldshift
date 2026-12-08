"""
선박 위치 · 항적 (GET /vessels/positions, S-01 「지도」 탭).

AIS 연동 전이라 가상 항적을 만든다. 배는 부두를 향해 직선으로 일정 선속으로 온다고 보고
    · 지나온 항적  예측 시각 기준 과거 6시간
    · 남은 경로    현재 위치 → 부두, 30분 간격 (재생 막대에 씀)
을 돌려준다. 예측 접안 시각은 최신 순서표의 예측값을 쓴다(재계산이 반영되도록).
"""

from __future__ import annotations

import math
from datetime import timedelta

from pydantic import BaseModel

from coldshift_ai.contracts import Vessel, VesselEta

from ..sim.terminal import PORT_LAT, PORT_LON


class TrackPoint(BaseModel):
    at: str
    lat: float
    lon: float


class VesselPosition(BaseModel):
    vessel_id: str
    name: str
    berth: str
    lat: float
    lon: float
    speed_kn: float
    remaining_nm: float
    schedule_eta: str
    eta: str
    eta_low: str
    eta_high: str
    reefer_count: int
    track: list[TrackPoint]
    route: list[TrackPoint]


class PositionsView(BaseModel):
    port: dict[str, float]
    issued_at: str
    vessels: list[VesselPosition]
    source: str


def _bearing_from_port(lat: float, lon: float) -> float:
    """부두에서 배를 본 방위(라디안). 평면 근사."""
    dy = lat - PORT_LAT
    dx = (lon - PORT_LON) * math.cos(math.radians(PORT_LAT))
    return math.atan2(dx, dy)


def _point(distance_nm: float, bearing: float) -> tuple[float, float]:
    lat = PORT_LAT + distance_nm * math.cos(bearing) / 60.0
    lon = PORT_LON + distance_nm * math.sin(bearing) / (60.0 * math.cos(math.radians(PORT_LAT)))
    return round(lat, 5), round(lon, 5)


def positions(vessels: list[Vessel], etas: list[VesselEta], issued_at) -> PositionsView:
    eta_by = {e.vessel_id: e for e in etas}
    out: list[VesselPosition] = []
    for v in vessels:
        e = eta_by[v.vessel_id]
        bearing = _bearing_from_port(v.lat, v.lon)

        track = []
        for h in range(6, 0, -1):  # 과거 6시간 → 1시간 전
            d = v.remaining_nm + v.speed_kn * h
            lat, lon = _point(d, bearing)
            track.append(TrackPoint(at=(issued_at - timedelta(hours=h)).isoformat(), lat=lat, lon=lon))

        route = []
        hours = v.remaining_nm / v.speed_kn if v.speed_kn > 0 else 0
        steps = max(1, math.ceil(hours * 2))
        for i in range(steps + 1):  # 30분 간격, 마지막은 부두
            t = min(hours, i * 0.5)
            d = max(0.0, v.remaining_nm - v.speed_kn * t)
            lat, lon = _point(d, bearing)
            route.append(TrackPoint(at=(issued_at + timedelta(hours=t)).isoformat(), lat=lat, lon=lon))

        out.append(VesselPosition(
            vessel_id=v.vessel_id, name=v.name, berth=v.berth, lat=v.lat, lon=v.lon,
            speed_kn=v.speed_kn, remaining_nm=v.remaining_nm,
            schedule_eta=v.schedule_eta.isoformat(), eta=e.eta.isoformat(),
            eta_low=e.eta_low.isoformat(), eta_high=e.eta_high.isoformat(),
            reefer_count=v.reefer_count, track=track, route=route,
        ))
    return PositionsView(
        port={"lat": PORT_LAT, "lon": PORT_LON},
        issued_at=issued_at.isoformat(),
        vessels=out,
        source="가상 항적 (AIS 연동 전)",
    )
