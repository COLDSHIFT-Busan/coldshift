"use client";

/**
 * 화면 공용 훅.
 *   useApi      GET 한 번 + 역할 · 지갑 · 실시간 알림이 바뀌면 다시 불러오기
 *   useAction   POST · PUT 실행 상태(진행 중 · 오류)
 *   useWidth    차트가 그릴 실제 폭 (ResizeObserver)
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError } from "./api";
import { useSession } from "./session";

export interface ApiState<T> {
  data: T | null;
  error: string | null;
  status: number | null;
  loading: boolean;
  reload: () => void;
}

/**
 * @param path    null 이면 부르지 않는다(필요한 값이 아직 없을 때)
 * @param refresh 이 종류의 실시간 알림이 오면 다시 불러온다
 */
export function useApi<T>(path: string | null, refresh: string[] = []): ApiState<T> {
  const { role, wallet, ready, lastEvent } = useSession();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [doneKey, setDoneKey] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  // 관심 있는 종류의 알림이 오면 그 알림 시각이 키가 되어 다시 부른다
  const eventKey = lastEvent && refresh.includes(lastEvent.kind) ? `${lastEvent.kind}@${lastEvent.at}` : null;

  const key = ready && path ? `${path}|${role}|${wallet}|${tick}|${eventKey}` : null;
  const loading = key !== null && key !== doneKey;

  useEffect(() => {
    if (!key || !path) return;
    let alive = true;
    api<T>(path, { role, wallet })
      .then((d) => {
        if (!alive) return;
        setData(d);
        setError(null);
        setStatus(200);
      })
      .catch((e: ApiError) => {
        if (!alive) return;
        setError(e.message);
        setStatus(e.status);
      })
      .finally(() => alive && setDoneKey(key));
    return () => {
      alive = false;
    };
    // key 가 path · role · wallet · tick · eventKey 를 모두 담는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, status, loading, reload };
}

export function useAction() {
  const { role, wallet } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(
    async <T>(path: string, method: "POST" | "PUT", body?: unknown): Promise<T | null> => {
      setBusy(true);
      setError(null);
      try {
        return await api<T>(path, { role, wallet }, { method, body });
      } catch (e) {
        setError((e as ApiError).message);
        return null;
      } finally {
        setBusy(false);
      }
    },
    [role, wallet],
  );
  return { run, busy, error, setError };
}

export function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}
