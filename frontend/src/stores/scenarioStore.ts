/**
 * Scenario Studio store — the bull/base/bear draft and the assumption overrides.
 *
 * The Scenario Studio feeds the First Chicago engine and the Monte Carlo
 * simulation (PRD FR-4.3). The draft lives client-side until it is pushed into
 * a valuation run.
 */

import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface Scenario {
  id: string;
  name: string;
  probability: number;
  /** Enterprise value for the scenario, in absolute currency units. */
  value: number;
  /** Optional per-scenario assumption overrides. */
  overrides: {
    terminal_g?: number;
    wacc?: number;
    revenue_growth?: number;
  };
}

export interface AssumptionOverrides {
  wacc: number;
  cost_of_equity: number;
  risk_free_rate: number;
  beta: number;
  tax_rate: number;
  terminal_g: number;
  seed: number;
  erp_vintage: string;
}

interface ScenarioState {
  scenarios: Scenario[];
  assumptions: AssumptionOverrides;
  /** Simulation settings passed to the Monte Carlo engine. */
  simulation: { enabled: boolean; paths: number; seed: number };
  setScenarios: (scenarios: Scenario[]) => void;
  updateScenario: (id: string, patch: Partial<Scenario>) => void;
  resetScenarios: () => void;
  setAssumptions: (patch: Partial<AssumptionOverrides>) => void;
  setSimulation: (patch: Partial<ScenarioState["simulation"]>) => void;
}

const DEFAULT_SCENARIOS: Scenario[] = [
  { id: "bull", name: "Bull", probability: 0.25, value: 12_900_000_000, overrides: {} },
  { id: "base", name: "Base", probability: 0.5, value: 10_200_000_000, overrides: {} },
  { id: "bear", name: "Bear", probability: 0.25, value: 7_800_000_000, overrides: {} },
];

const DEFAULT_ASSUMPTIONS: AssumptionOverrides = {
  wacc: 0.085,
  cost_of_equity: 0.1,
  risk_free_rate: 0.043,
  beta: 1.15,
  tax_rate: 0.21,
  terminal_g: 0.03,
  seed: 42,
  erp_vintage: "2026-01",
};

export const useScenarioStore = create<ScenarioState>()(
  persist(
    (set) => ({
      scenarios: DEFAULT_SCENARIOS,
      assumptions: DEFAULT_ASSUMPTIONS,
      simulation: { enabled: true, paths: 10_000, seed: 42 },
      setScenarios: (scenarios) => set({ scenarios }),
      updateScenario: (id, patch) =>
        set((state) => ({
          scenarios: state.scenarios.map((scenario) =>
            scenario.id === id ? { ...scenario, ...patch } : scenario,
          ),
        })),
      resetScenarios: () => set({ scenarios: DEFAULT_SCENARIOS }),
      setAssumptions: (patch) =>
        set((state) => ({ assumptions: { ...state.assumptions, ...patch } })),
      setSimulation: (patch) =>
        set((state) => ({ simulation: { ...state.simulation, ...patch } })),
    }),
    { name: "valor-scenarios" },
  ),
);

/** Total probability of the draft scenarios — must be 1.0 to run First Chicago. */
export function scenarioProbability(scenarios: Scenario[]): number {
  return scenarios.reduce((total, scenario) => total + scenario.probability, 0);
}
