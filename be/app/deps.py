"""
권한 검사 (BE-12) — 시연판 모의 인증.

요청 머리글
    X-Role    terminal | investor | operator | public   (없으면 public)
    X-Wallet  투자자 지갑 주소 (투자자 화면에서만 필요)

머리글은 누구나 꾸밀 수 있으므로 시연 전용이다. COLDSHIFT_MOCK_AUTH=0 이면 머리글을 무시하고 전부 public.
실서비스 단계에서는 Supabase Auth 토큰 + 본인 확인 결과로 같은 Actor 를 만든다.
라우터는 require(...) 만 쓰므로 인증 방식이 바뀌어도 라우터 코드는 그대로다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status

from . import config
from .models import Role


@dataclass(frozen=True)
class Actor:
    role: Role
    wallet: str | None

    @property
    def name(self) -> str:
        """감사 기록에 남길 이름."""
        return f"{self.role.value}:{self.wallet}" if self.wallet else self.role.value


def get_actor(
    x_role: str | None = Header(default=None, description="terminal · investor · operator · public"),
    x_wallet: str | None = Header(default=None, description="투자자 지갑 주소"),
) -> Actor:
    if not config.MOCK_AUTH:  # 모의 인증을 끈 배포 — 머리글을 믿지 않는다
        return Actor(role=Role.PUBLIC, wallet=None)
    try:
        role = Role(x_role) if x_role else Role.PUBLIC
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"알 수 없는 역할: {x_role}")
    return Actor(role=role, wallet=x_wallet.strip() if x_wallet else None)


def require(*roles: Role):
    """허용 역할 검사 의존성. 운영사는 모든 화면을 볼 수 있다(관리 · 점검 목적)."""

    def checker(actor: Actor = Depends(get_actor)) -> Actor:
        if actor.role is Role.OPERATOR or actor.role in roles:
            return actor
        raise HTTPException(status.HTTP_403_FORBIDDEN, "이 화면에 접근할 권한이 없습니다")

    return checker


def require_wallet(actor: Actor = Depends(require(Role.INVESTOR))) -> Actor:
    """투자자 + 지갑 주소 필수."""
    if not actor.wallet:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "지갑을 먼저 연결해 주세요 (X-Wallet)")
    return actor
