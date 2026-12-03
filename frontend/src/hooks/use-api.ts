"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

type Query = Record<string, string | number | boolean | null | undefined>;

interface Result<T> {
  key: string | null;
  data: T | null;
  error: string | null;
}

/**
 * Fetch JSON from the API with loading/error state and a manual reload.
 * State is keyed by request, so `loading` is derived and no state is reset inside the effect.
 * The previous data stays visible while a new request is in flight.
 */
export function useApi<T>(path: string | null, query?: Query) {
  const [nonce, setNonce] = useState(0);
  const queryKey = JSON.stringify(query ?? {});
  const key = path === null ? null : `${path}|${queryKey}|${nonce}`;
  const [result, setResult] = useState<Result<T>>({ key: null, data: null, error: null });

  useEffect(() => {
    if (path === null || key === null) return;
    const controller = new AbortController();
    api<T>(path, { query: JSON.parse(queryKey) as Query, signal: controller.signal })
      .then((data) => setResult({ key, data, error: null }))
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setResult((prev) => ({ key, data: prev.data, error: err instanceof Error ? err.message : "Request failed" }));
      });
    return () => controller.abort();
  }, [path, queryKey, key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return {
    data: result.data,
    error: result.error,
    loading: key !== null && result.key !== key,
    reload,
  };
}
