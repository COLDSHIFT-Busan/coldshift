import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";

import { SessionProvider } from "@/lib/session";

import "./globals.css";

// 한글 본문 글꼴 — 패키지에 든 가변 글꼴을 직접 써서 외부 글꼴 서버에 의존하지 않는다
const pretendard = localFont({
  src: "../../node_modules/pretendard/dist/web/variable/woff2/PretendardVariable.woff2",
  variable: "--font-pretendard",
  weight: "45 920",
  display: "swap",
});

export const metadata: Metadata = {
  title: "COLDSHIFT — 냉동 컨테이너 피크 이동 · 절감 배분",
  description: "부산항 냉동 컨테이너 전력 피크를 옮기고, 줄인 전기요금을 기록 · 검증 · 배분하는 시연판",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#f4f5f8",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko" className={`${pretendard.variable} h-full antialiased`}>
      <body className="min-h-full">
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
