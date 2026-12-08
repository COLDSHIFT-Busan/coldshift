"use client";

/**
 * 첫 화면 — 역할에 맞는 첫 탭으로 보낸다.
 *   터미널 담당자 · 운영사 → S-01 내일 예측, 투자자 → S-06, 누구나 → S-07
 * 모바일로 처음 들어온 사람은 S-00 온보딩부터 본다.
 */

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useSession } from "@/lib/session";

const FIRST: Record<string, string> = {
  terminal: "/forecast",
  operator: "/forecast",
  investor: "/investor",
  public: "/verify",
};

export default function Home() {
  const { role, ready } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (!ready) return;
    const seen = localStorage.getItem("coldshift.onboarded") === "1";
    if (!seen && window.matchMedia("(max-width: 767px)").matches) router.replace("/start");
    else router.replace(FIRST[role]);
  }, [ready, role, router]);

  return null;
}
