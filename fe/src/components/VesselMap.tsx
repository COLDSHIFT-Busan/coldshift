"use client";

/**
 * 선박 위치 지도 (S-01 「지도」 탭 · OP-01).
 *
 *   바탕     OpenFreeMap Positron 벡터 지도 (키 불필요) — 피그마 지도 화면(147:128)과 같은 연회색 톤
 *   회색 점선  지나온 항적(track)
 *   주황 점선  남은 경로(route) — 예측 도착 시각에 부두에 닿는다
 *   재생 막대  기준 시각부터 마지막 도착까지 배 위치를 시간에 따라 움직인다
 *
 * 위치는 BE 가 만든 가상 항적이다(AIS 연동 전). 화면 아래에 출처를 함께 적는다.
 */

import "maplibre-gl/dist/maplibre-gl.css";

import * as maplibregl from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";

import { hhmm } from "@/lib/format";
import type { PositionsView, TrackPoint, VesselPosition } from "@/lib/types";

// 바탕 지도 — OpenFreeMap Positron (전 세계 벡터 지도 · 키 불필요 · 고해상도 화면에서도 선명)
// 예전 Esri 256px 래스터는 확대 · 레티나에서 흐려 교체했다
const STYLE = "https://tiles.openfreemap.org/styles/positron";

// 지도 워커 주소 — scripts/copy-maplibre-worker.mjs 가 public/maplibre/ 에 복사해 둔 파일
const WORKER_PATH = "/maplibre/maplibre-gl-worker.mjs";

/** 시각 t(ms)에 배가 있는 위치 — 항적 + 경로 점 사이를 직선 보간한다. */
function positionAt(points: TrackPoint[], t: number): [number, number] {
  const ts = points.map((p) => new Date(p.at).getTime());
  if (t <= ts[0]) return [points[0].lon, points[0].lat];
  for (let i = 1; i < points.length; i++) {
    if (t <= ts[i]) {
      const k = (t - ts[i - 1]) / Math.max(1, ts[i] - ts[i - 1]);
      return [points[i - 1].lon + (points[i].lon - points[i - 1].lon) * k, points[i - 1].lat + (points[i].lat - points[i - 1].lat) * k];
    }
  }
  const last = points[points.length - 1];
  return [last.lon, last.lat];
}

/** 표지 HTML 에 넣는 서버 값은 이스케이프한다(주입 방지). */
function esc(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

function pathOf(v: VesselPosition): TrackPoint[] {
  return [...v.track, ...v.route.slice(1)];
}

type MarkerMap = Record<string, { m: maplibregl.Marker; el: HTMLDivElement }>;

/** 표지 위치 · 내용 갱신 — 선택 여부 · 도착 여부에 따라 색을 바꾼다. */
function drawMarkers(
  vessels: VesselPosition[],
  markers: MarkerMap,
  paths: Record<string, TrackPoint[]>,
  selected: string | null,
  now: number,
) {
  vessels.forEach((v) => {
    const mk = markers[v.vessel_id];
    if (!mk) return;
    const arrived = now >= new Date(v.eta).getTime();
    const sel = selected === v.vessel_id;
    const color = arrived ? "#008C5A" : sel ? "#7C3AED" : "#E8590C";
    mk.m.setLngLat(positionAt(paths[v.vessel_id], now));
    mk.el.innerHTML = `<div style="display:flex;align-items:center;gap:6px">
        <span style="width:14px;height:14px;border-radius:99px;background:#fff;border:3px solid ${color}"></span>
        <span style="background:#fff;border:1.5px solid ${color};color:#14142B;font:700 11px Pretendard,sans-serif;padding:3px 8px;border-radius:99px;white-space:nowrap;box-shadow:0 2px 8px rgba(20,20,43,.12)">
          ${esc(v.vessel_id)} <span style="color:${color}">${arrived ? "도착" : "예측 " + esc(hhmm(v.eta))}</span></span></div>`;
    mk.el.style.zIndex = sel ? "5" : "1";
  });
}

export function VesselMap({ data, selected, onSelect }: { data: PositionsView; selected: string | null; onSelect: (id: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const markers = useRef<MarkerMap>({});

  const t0 = new Date(data.issued_at).getTime();
  const t1 = Math.max(...data.vessels.map((v) => new Date(v.route[v.route.length - 1]?.at ?? v.eta).getTime()));
  const [t, setT] = useState(t0);
  const [playing, setPlaying] = useState(false);

  const paths = useMemo(() => Object.fromEntries(data.vessels.map((v) => [v.vessel_id, pathOf(v)])), [data]);

  // 지도 만들기 (한 번)
  useEffect(() => {
    if (!box.current) return;
    // 번들러가 워커 파일을 내보내지 않으므로 정적 파일 주소를 직접 알려 준다 (없으면 지도가 빈 화면)
    maplibregl.setWorkerUrl(new URL(WORKER_PATH, window.location.origin).href);
    const m = new maplibregl.Map({
      container: box.current,
      style: STYLE,
      center: [data.port.lon - 0.6, data.port.lat - 0.9],
      zoom: 6.4,
      attributionControl: { compact: true },
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.current = m;

    m.on("load", () => {
      // 지명은 한국어 한 줄로 — Positron 기본은 「영문 + 현지어」 두 줄이라 화면이 번잡하다 (한국어 이름이 없으면 기본 이름)
      for (const layer of m.getStyle().layers ?? []) {
        if (layer.type === "symbol" && m.getLayoutProperty(layer.id, "text-field") !== undefined) {
          m.setLayoutProperty(layer.id, "text-field", ["coalesce", ["get", "name:ko"], ["get", "name"]]);
        }
      }

      // 모든 배의 항적 · 경로 · 부두가 한 화면에 들어오게 범위를 맞춘다
      const bounds = new maplibregl.LngLatBounds([data.port.lon, data.port.lat], [data.port.lon, data.port.lat]);
      data.vessels.forEach((v) => [...v.track, ...v.route].forEach((p) => bounds.extend([p.lon, p.lat])));
      m.fitBounds(bounds, { padding: { top: 70, bottom: 40, left: 40, right: 150 }, duration: 0, maxZoom: 9 });

      const lines = (key: "track" | "route") => ({
        type: "FeatureCollection" as const,
        features: data.vessels.map((v) => ({
          type: "Feature" as const,
          properties: { id: v.vessel_id },
          geometry: { type: "LineString" as const, coordinates: v[key].map((p) => [p.lon, p.lat]) },
        })),
      });
      m.addSource("track", { type: "geojson", data: lines("track") });
      m.addSource("route", { type: "geojson", data: lines("route") });
      m.addLayer({ id: "track", type: "line", source: "track", paint: { "line-color": "#8E91A5", "line-width": 1.6, "line-dasharray": [2, 2] } });
      m.addLayer({ id: "route", type: "line", source: "route", paint: { "line-color": "#E8590C", "line-width": 1.8, "line-dasharray": [3, 2] } });

      // 부두
      const port = document.createElement("div");
      port.innerHTML = `<div style="display:flex;align-items:center;gap:6px"><span style="width:12px;height:12px;border-radius:99px;background:#14142B;border:2.5px solid #fff;box-shadow:0 0 0 1px #14142B"></span><span style="background:#14142B;color:#fff;font:700 11px Pretendard,sans-serif;padding:4px 8px;border-radius:7px;white-space:nowrap">부산 신항 · 가상 터미널</span></div>`;
      new maplibregl.Marker({ element: port, anchor: "left", offset: [-6, 0] }).setLngLat([data.port.lon, data.port.lat]).addTo(m);

      // 배 표지
      data.vessels.forEach((v) => {
        const el = document.createElement("div");
        el.style.cursor = "pointer";
        el.addEventListener("click", () => onSelect(v.vessel_id));
        const mk = new maplibregl.Marker({ element: el, anchor: "left", offset: [-7, 0] })
          .setLngLat(positionAt(paths[v.vessel_id], t0))
          .addTo(m);
        markers.current[v.vessel_id] = { m: mk, el };
      });
      drawMarkers(data.vessels, markers.current, paths, null, t0);
    });
    return () => {
      m.remove();
      map.current = null;
      markers.current = {};
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  useEffect(() => drawMarkers(data.vessels, markers.current, paths, selected, t), [data, paths, selected, t]);

  // 선택한 배로 이동
  useEffect(() => {
    if (!selected || !map.current) return;
    map.current.easeTo({ center: positionAt(paths[selected], t), zoom: Math.max(map.current.getZoom(), 7), duration: 600 });
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  // 재생 — 실제 1초에 5시간씩(0.1초마다 30분). 끝에 닿으면 저절로 멈춘다
  const running = playing && t < t1;
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setT((cur) => Math.min(cur + 30 * 60_000, t1)), 100);
    return () => clearInterval(id);
  }, [running, t1]);

  return (
    <div className="flex h-full flex-col">
      <div className="relative min-h-[360px] flex-1 overflow-hidden rounded-[12px] border border-line">
        {/* 위치는 인라인으로 준다 — maplibre CSS 의 .maplibregl-map{position:relative} 가 Tailwind absolute 를 덮어써 높이 0 이 되던 문제 */}
        <div ref={box} style={{ position: "absolute", inset: 0 }} />
        <div className="absolute top-3 left-3 z-10 flex gap-3 rounded-[8px] bg-white/90 px-3 py-1.5 text-[11.5px] text-muted shadow-sm">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-4 border-t-2 border-dashed border-[#8E91A5]" />
            지나온 항적
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-4 border-t-2 border-dashed border-orange" />
            남은 경로 · 예측 도착
          </span>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-3 rounded-[12px] border border-line bg-white px-4 py-3">
        <button
          onClick={() => {
            if (t >= t1) setT(t0);
            setPlaying(!running);
          }}
          className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-purple text-white"
          aria-label={running ? "멈춤" : "재생"}
        >
          {running ? "❚❚" : "▶"}
        </button>
        <span className="hidden shrink-0 rounded-full bg-orange-soft px-2 py-0.5 text-[11px] font-bold text-orange sm:inline">가상 항적 재생</span>
        <input
          type="range"
          min={t0}
          max={t1}
          step={15 * 60_000}
          value={t}
          onChange={(e) => {
            setPlaying(false);
            setT(Number(e.target.value));
          }}
          className="h-1 flex-1 accent-[#9945FF]"
        />
        <span className="num w-[86px] shrink-0 text-right text-[13px] font-bold text-ink">
          {new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(t)}
        </span>
      </div>
    </div>
  );
}
