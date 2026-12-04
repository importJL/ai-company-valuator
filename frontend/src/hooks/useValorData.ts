/**
 * Query hooks — the single place where the frontend talks to the backend.
 *
 * TanStack Query owns every piece of server state; components never call
 * `fetch` directly (PRD A6 names TanStack Query).
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api } from "@/lib/api";
import type {
  AcquisitionReport,
  BacktestResult,
  CompanyReadiness,
  PeerSetResult,
  CompanyResolveResponse,
  DataStats,
  DatasetRecord,
  MethodsResponse,
  RunDetail,
  SourceHealthResponse,
  SourcesResponse,
  StoredCompany,
  SyncResult,
  ValuationRequest,
  ValuationResponse,
} from "@/types/api";

export const queryKeys = {
  sources: ["sources"] as const,
  methods: ["methods"] as const,
  company: (query: string) => ["company", query] as const,
  valuation: (companyId: string, asOf: string) =>
    ["valuation", companyId, asOf] as const,
  run: (runId: string) => ["run", runId] as const,
  backtest: (dealSet: string) => ["backtest", dealSet] as const,
  sourceHealth: ["source-health"] as const,
  dataStats: ["data-stats"] as const,
  companies: (query: string) => ["companies", query] as const,
  datasets: ["datasets"] as const,
};

/* --------------------------------------------------------------- sources -- */

export function useSources() {
  return useQuery({
    queryKey: queryKeys.sources,
    queryFn: () => api.get<SourcesResponse>("/sources"),
    staleTime: 5 * 60 * 1000,
  });
}

/* --------------------------------------------------------------- methods -- */

export function useMethods() {
  return useQuery({
    queryKey: queryKeys.methods,
    queryFn: () => api.get<MethodsResponse>("/methods"),
    staleTime: 5 * 60 * 1000,
  });
}

/* --------------------------------------------------------------- company -- */

export function useCompany(query: string) {
  return useQuery({
    queryKey: queryKeys.company(query),
    queryFn: () =>
      api.post<CompanyResolveResponse>("/companies/resolve", { query }),
    enabled: query.trim().length > 0,
    staleTime: 60 * 1000,
  });
}

/* ------------------------------------------------------------- valuation -- */

export function useValuation(companyId: string, asOf: string) {
  return useQuery({
    queryKey: queryKeys.valuation(companyId, asOf),
    queryFn: () =>
      api.post<ValuationResponse>("/valuations", {
        company_id: companyId,
        as_of: asOf,
      } satisfies ValuationRequest),
    staleTime: 60 * 1000,
  });
}

export function useRunValuation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: ValuationRequest) =>
      api.post<ValuationResponse>("/valuations", request),
    onSuccess: (data) => {
      queryClient.setQueryData(
        queryKeys.valuation(data.run.company_id, data.run.as_of),
        data,
      );
    },
  });
}

export function useRun(runId: string | null) {
  return useQuery({
    queryKey: queryKeys.run(runId ?? "none"),
    queryFn: () => api.get<RunDetail>(`/runs/${runId}`),
    enabled: Boolean(runId),
  });
}

/* -------------------------------------------------------------- backtest -- */

export function useBacktest(dealSet = "historical-v1") {
  return useQuery({
    queryKey: queryKeys.backtest(dealSet),
    queryFn: () =>
      api.post<BacktestResult>("/backtests", { deal_set: dealSet }),
    staleTime: 10 * 60 * 1000,
  });
}


/* ------------------------------------------------------------ data layer -- */

export function useSourceHealth() {
  return useQuery({
    queryKey: queryKeys.sourceHealth,
    queryFn: () => api.get<SourceHealthResponse>("/sources/health"),
    staleTime: 30_000,
  });
}

export function useDataStats() {
  return useQuery({
    queryKey: queryKeys.dataStats,
    queryFn: () => api.get<DataStats>("/data/stats"),
    staleTime: 30_000,
  });
}

export function useStoredCompanies(query = "") {
  return useQuery({
    queryKey: queryKeys.companies(query),
    queryFn: () =>
      api.get<{ companies: StoredCompany[]; count: number }>(
        `/data/companies${query ? `?q=${encodeURIComponent(query)}` : ""}`,
      ),
    staleTime: 60_000,
  });
}

export function useDatasets() {
  return useQuery({
    queryKey: queryKeys.datasets,
    queryFn: () => api.get<{ datasets: DatasetRecord[] }>("/datasets"),
    staleTime: 60_000,
  });
}

/** Fetch a registered source live and store it (PRD FR-1.2). */
export function useSyncSource() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { sourceId: string; key?: string; companyId?: string; force?: boolean }) =>
      api.post<SyncResult>(`/sources/${input.sourceId}/sync`, {
        key: input.key ?? "",
        company_id: input.companyId ?? null,
        force: input.force ?? true,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.sourceHealth });
      void queryClient.invalidateQueries({ queryKey: queryKeys.dataStats });
      void queryClient.invalidateQueries({ queryKey: ["sources"] });
      void queryClient.invalidateQueries({ queryKey: ["companies"] });
    },
  });
}


/* ------------------------------------------------------------- readiness -- */

/** Download whatever is missing or stale for a company (PRD FR-1.2). */
export function useCompanySync() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { ticker: string; force?: boolean }) =>
      api.post<AcquisitionReport>(`/companies/${input.ticker}/sync`, {
        force: input.force ?? true,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["readiness"] });
      void queryClient.invalidateQueries({ queryKey: ["valuation"] });
      void queryClient.invalidateQueries({ queryKey: queryKeys.dataStats });
    },
  });
}

export function useCompanyReadiness(ticker: string | null) {
  return useQuery({
    queryKey: ["readiness", ticker],
    queryFn: () => api.get<CompanyReadiness>(`/companies/${ticker}/readiness`),
    enabled: Boolean(ticker),
    staleTime: 30_000,
  });
}

/** Build the peer set (same industry, prices and multiples when available). */
export function usePeerSet() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { ticker: string }) =>
      api.post<PeerSetResult>(`/companies/${input.ticker}/peers`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["readiness"] });
      void queryClient.invalidateQueries({ queryKey: ["valuation"] });
    },
  });
}
