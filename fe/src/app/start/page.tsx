"use client";

/**
 * S-00 시작 (모바일 온보딩) — 투자자 · 일반 · FE-01
 *
 * 처음 들어온 모바일 사용자에게 서비스를 세 장으로 소개한다. app/page.tsx 가 첫 방문일 때 이리로 보낸다.
 *
 *   스플래시 → 슬라이드 1 · 2 · 3 → 「지갑 연결하고 시작」(투자자 앱) 또는 「먼저 둘러보기」(검증 화면)
 *
 * 다 보면 localStorage 에 coldshift.onboarded=1 을 남겨 다음부터는 건너뛴다.
 * 배경 그림은 생성 이미지를 Real-ESRGAN 으로 2배 키운 것(public/onboarding). 글자는 그림에 굽지 않고 위에 얹는다.
 */

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Logo } from "@/components/Logo";
import { useSession } from "@/lib/session";

/** 슬라이드 문구 — 날짜 · 금액 약속은 넣지 않는다 */
const SLIDES = [
  {
    img: "/onboarding/1.webp",
    // 「가장 많이 쓴다」 · 「한꺼번에」는 시간대별 실측 근거가 없어 쓰지 않는다 — 도착 시간에 맞춰 쓰는 구조만 말한다
    title: "비싼 시간의 전력을\n다른 시간으로 옮깁니다",
    body: "냉동 컨테이너는 요금이 아니라 배 도착 시간에 맞춰 전기를 씁니다. 가장 비싼 저녁 6~9시에도 내려오는 대로 꽂히는 전력을 AI 가 다른 시간으로 나눕니다. 화물 온도는 허용 범위 안에서 지킵니다.",
  },
  {
    img: "/onboarding/2.webp",
    title: "줄인 전기요금을\n매달 나눕니다",
    body: "설비 도입비를 토큰으로 모으고, 매달 확정된 절감액에서 투자자 몫을 보유 수량만큼 배분합니다. 정해진 이자가 아니라 실적 연동입니다.",
  },
  {
    img: "/onboarding/3.webp",
    title: "모든 기록은\n누구나 확인합니다",
    body: "정산 원본의 지문을 블록체인에 남깁니다. 내려받은 파일이 기록과 같은지 이 휴대폰에서 바로 대조할 수 있습니다.",
  },
];

export default function StartPage() {
  const router = useRouter();
  const { setRole, connectWallet } = useSession();
  const [step, setStep] = useState(-1); // -1 = 스플래시, 0~2 = 슬라이드

  /** 온보딩을 마쳤다고 남기고 이동 */
  const finish = async (to: "investor" | "public") => {
    localStorage.setItem("coldshift.onboarded", "1");
    if (to === "investor") {
      setRole("investor");
      await connectWallet(); // Phantom 이 있으면 Phantom, 없으면 모의 지갑
      router.replace("/investor");
    } else {
      setRole("public");
      router.replace("/verify");
    }
  };

  // ── 스플래시 ──
  if (step < 0) {
    return (
      <main className="flex min-h-dvh flex-col items-center justify-center bg-navy px-8 text-white">
        <div className="fade-up flex flex-col items-center">
          <Logo inverse size={40} />
          <p className="mt-5 text-center text-[15px] leading-relaxed text-white/70">
            부산항 냉동 컨테이너 전력 피크를
            <br />
            옮기고, 줄인 요금을 나눕니다
          </p>
        </div>
        <button onClick={() => setStep(0)} className="mt-16 h-[52px] w-full max-w-[340px] rounded-[14px] bg-white text-[16px] font-bold text-ink">
          시작하기
        </button>
        <button onClick={() => finish("public")} className="mt-4 text-[13.5px] text-white/60 underline-offset-4 hover:underline">
          건너뛰기
        </button>
      </main>
    );
  }

  const s = SLIDES[step];
  const last = step === SLIDES.length - 1;

  return (
    <main className="relative flex min-h-dvh flex-col overflow-hidden bg-navy text-white">
      {/* 배경 그림 — 아래쪽을 어둡게 덮어 글자가 어떤 그림 위에서도 읽히도록 */}
      <Image key={s.img} src={s.img} alt="" fill priority sizes="100vw" className="fade-up object-cover" />
      <div className="absolute inset-0 bg-gradient-to-b from-navy/10 via-navy/30 to-navy/95" />

      <div className="relative flex items-center justify-between px-6 pt-6">
        <Logo inverse size={22} />
        {!last && (
          <button onClick={() => finish("public")} className="text-[13px] text-white/70">
            건너뛰기
          </button>
        )}
      </div>

      <div className="relative mt-auto px-6 pb-8">
        <h1 key={step} className="fade-up text-[28px] leading-[1.28] font-bold tracking-[-0.03em] whitespace-pre-line">
          {s.title}
        </h1>
        <p className="mt-3 text-[14.5px] leading-relaxed text-white/80">{s.body}</p>

        {/* 진행 점 — 누르면 그 장으로 */}
        <div className="mt-7 flex gap-2">
          {SLIDES.map((x, i) => (
            <button
              key={x.img}
              aria-label={`${i + 1}번째 장`}
              onClick={() => setStep(i)}
              className={`h-1.5 rounded-full transition-all ${i === step ? "w-7 bg-green" : "w-1.5 bg-white/40"}`}
            />
          ))}
        </div>

        {last ? (
          <div className="mt-7 grid gap-3">
            <button onClick={() => finish("investor")} className="h-[52px] rounded-[14px] bg-purple text-[16px] font-bold text-white">
              지갑 연결하고 시작
            </button>
            <button onClick={() => finish("public")} className="h-[52px] rounded-[14px] border border-white/30 text-[15px] font-semibold text-white">
              먼저 둘러보기
            </button>
            <p className="text-center text-[11.5px] text-white/50">솔라나 Devnet(시험망) — 실제 자산은 오가지 않습니다</p>
          </div>
        ) : (
          <button onClick={() => setStep(step + 1)} className="mt-7 h-[52px] w-full rounded-[14px] bg-white text-[16px] font-bold text-ink">
            다음
          </button>
        )}
      </div>
    </main>
  );
}
