/**
 * MapLibre 지도 워커 파일을 public/maplibre/ 로 복사한다 (predev · prebuild 에서 자동 실행).
 *
 * 이유
 *   maplibre-gl v6 은 지도 타일 계산을 별도 워커(maplibre-gl-worker.mjs)에서 돌리고,
 *   그 파일을 「자기 번들 파일 옆」에서 찾는다(import.meta.url 기준).
 *   Next(Turbopack) 번들은 이 워커 파일을 내보내지 않아 「Worker failed to load」로 지도가 빈 화면이 된다.
 *   → 워커를 정적 파일로 두고 VesselMap 에서 setWorkerUrl 로 이 주소를 알려 준다.
 *
 * 설치된 maplibre-gl 버전의 파일을 매번 복사하므로 버전이 바뀌어도 어긋나지 않는다.
 */
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// maplibre-gl 의 package.json 위치로 dist 폴더를 찾는다 (exports 에 ./package.json 공개됨)
const dist = join(dirname(require.resolve("maplibre-gl/package.json")), "dist");
const outDir = join(root, "public", "maplibre");

mkdirSync(outDir, { recursive: true });
copyFileSync(join(dist, "maplibre-gl-worker.mjs"), join(outDir, "maplibre-gl-worker.mjs"));
console.log("maplibre 워커 복사 완료 → public/maplibre/maplibre-gl-worker.mjs");
