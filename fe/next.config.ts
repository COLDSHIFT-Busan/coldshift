import type { NextConfig } from "next";

/**
 * COLDSHIFT 화면 설정.
 *
 * 화면은 전부 브라우저에서 BE(FastAPI)를 호출하는 클라이언트 화면이라
 * 서버 렌더링 캐시 옵션은 쓰지 않는다.
 */
const nextConfig: NextConfig = {
  // 개발 서버가 저장소에 도구용 안내 파일을 만들지 않게 한다
  agentRules: false,
  // 개발 서버 표시(왼쪽 아래 아이콘)가 시연 조작판을 가리지 않게 끈다
  devIndicators: false,
  experimental: {
    agentUpgrade: false,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
