"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getApiBaseUrl, getMeta } from "@/lib/api";
import type { MetaResponse } from "@/lib/types";

interface MetaContextValue {
  meta: MetaResponse | null;
  season: string;
  setSeason: (season: string) => void;
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

const MetaContext = createContext<MetaContextValue | null>(null);

export function MetaProvider({ children }: { children: React.ReactNode }) {
  const [season, setSeasonState] = useState<string>("2026-27");
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState<number>(0);

  const loadMeta = useCallback((targetSeason?: string, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    getMeta(targetSeason, signal)
      .then((data) => {
        setMeta(data);
        if (data.active_season) {
          setSeasonState(data.active_season);
        }
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        const msg = err instanceof Error ? err.message : "Failed to load API metadata";
        setError(`${msg} (API: ${getApiBaseUrl()})`);
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadMeta(season || undefined, controller.signal);
    return () => controller.abort();
  }, [season, nonce, loadMeta]);

  const setSeason = useCallback((next: string) => {
    setSeasonState(next);
  }, []);

  const refresh = useCallback(() => {
    setNonce((n) => n + 1);
  }, []);

  return (
    <MetaContext.Provider value={{ meta, season, setSeason, loading, error, refresh }}>
      {children}
    </MetaContext.Provider>
  );
}

export function useMeta(): MetaContextValue {
  const ctx = useContext(MetaContext);
  if (!ctx) {
    throw new Error("useMeta must be used inside MetaProvider");
  }
  return ctx;
}
