import { create } from "zustand";

import type { ValuationResponse } from "@/types/api";

/**
 * The current run — shared by the toolbar (which starts a run) and the frames
 * (which display it). TanStack Query owns the cache; this store owns "which
 * company are we looking at, and what did the last run say".
 */
interface ValuationState {
  ticker: string;
  response: ValuationResponse | null;
  running: boolean;
  error: string | null;
  setTicker: (ticker: string) => void;
  setResponse: (response: ValuationResponse) => void;
  setRunning: (running: boolean) => void;
  setError: (error: string | null) => void;
  clear: () => void;
}

export const useValuationStore = create<ValuationState>()((set) => ({
  ticker: "MSFT",
  response: null,
  running: false,
  error: null,
  setTicker: (ticker) => set({ ticker: ticker.toUpperCase() }),
  setResponse: (response) => set({ response, running: false, error: null }),
  setRunning: (running) => set({ running }),
  setError: (error) =>
    set((state) => ({ error, running: error === null ? state.running : false })),
  clear: () => set({ response: null, error: null }),
}));
