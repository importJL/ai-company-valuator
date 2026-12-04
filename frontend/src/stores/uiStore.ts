/**
 * UI store — client-only state (selection, filters, layout).
 *
 * Server state lives in TanStack Query; this store holds the *view* state that
 * must survive navigation between frames.
 */

import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ThemeMode = "light" | "dark" | "system";

interface UiState {
  /** Method selected in the Method Inspector. */
  selectedMethod: string | null;
  /** Frame the user came from (used for breadcrumbs and the back button). */
  lastVisited: string;
  /** Show the provenance drawer for a specific value token. */
  provenanceToken: string | null;
  /** Sidebar collapsed on small viewports. */
  sidebarCollapsed: boolean;
  theme: ThemeMode;
  setSelectedMethod: (method: string | null) => void;
  setLastVisited: (path: string) => void;
  setProvenanceToken: (token: string | null) => void;
  toggleSidebar: () => void;
  setTheme: (theme: ThemeMode) => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      selectedMethod: null,
      lastVisited: "/",
      provenanceToken: null,
      sidebarCollapsed: false,
      theme: "system",
      setSelectedMethod: (method) => set({ selectedMethod: method }),
      setLastVisited: (path) => set({ lastVisited: path }),
      setProvenanceToken: (token) => set({ provenanceToken: token }),
      toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
      setTheme: (theme) => set({ theme }),
    }),
    { name: "valor-ui" },
  ),
);
