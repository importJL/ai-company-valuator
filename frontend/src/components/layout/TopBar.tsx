import { Button, Chip, InputGroup, Spinner, Tooltip, useTheme } from "@heroui/react";
import { useState } from "react";

import { Icon } from "@/components/ui/Icon";
import { api } from "@/lib/api";
import { useScenarioStore } from "@/stores/scenarioStore";
import { useValuationStore } from "@/stores/valuationStore";
import type { ValuationResponse } from "@/types/api";

/**
 * Top bar — the global run context.
 *
 * The company is a **real ticker**: typing one and pressing *Value* resolves it
 * against the locally stored SEC ticker map, downloads whatever is missing or
 * stale, and calculates on the stored facts. A ticker VALOR has never seen is
 * pulled in on demand.
 */
export function TopBar() {
  const [draft, setDraft] = useState<string | null>(null);
  const { resolvedTheme, setTheme } = useTheme("system");
  const ticker = useValuationStore((state) => state.ticker);
  const setTicker = useValuationStore((state) => state.setTicker);
  const setResponse = useValuationStore((state) => state.setResponse);
  const setRunning = useValuationStore((state) => state.setRunning);
  const setError = useValuationStore((state) => state.setError);
  const running = useValuationStore((state) => state.running);
  const error = useValuationStore((state) => state.error);

  const assumptions = useScenarioStore((state) => state.assumptions);
  const simulation = useScenarioStore((state) => state.simulation);

  const handleValue = async () => {
    const symbol = (draft ?? ticker).trim().toUpperCase();
    if (!symbol) return;
    setTicker(symbol);
    setRunning(true);
    setError(null);
    try {
      const response = await api.post<ValuationResponse>("/valuations", {
        ticker: symbol,
        as_of: new Date().toISOString().slice(0, 10),
        methods: [
          "dcf_enterprise",
          "rim",
          "trading_comps",
          "precedent_txns",
          "first_chicago",
          "book_value",
          "adjusted_nav",
          "replacement_cost",
          "monte_carlo_dcf",
        ],
        assumptions: {
          wacc: assumptions.wacc,
          terminal_g: assumptions.terminal_g,
          tax_rate: assumptions.tax_rate,
          beta: assumptions.beta,
          seed: assumptions.seed,
        },
        simulation: {
          enabled: simulation.enabled,
          paths: simulation.paths,
          seed: simulation.seed,
        },
        ensemble: { algorithm: "auto" },
      });
      setResponse(response);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "the valuation failed");
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Tooltip>
        <Tooltip.Trigger>
          <span className="inline-flex">
            <InputGroup className="w-56">
              <InputGroup.Prefix>
                {running ? <Spinner size="sm" /> : <Icon name="search" size={15} />}
              </InputGroup.Prefix>
              <InputGroup.Input
                aria-label="Ticker"
                aria-busy={running}
                onChange={(event) => setDraft(event.target.value.toUpperCase())}
                onKeyDown={(event) => {
                  if (event.key === "Enter") void handleValue();
                }}
                placeholder="Ticker, e.g. MSFT"
                value={draft ?? ticker}
              />
            </InputGroup>
          </span>
        </Tooltip.Trigger>
        <Tooltip.Content>
          <div className="max-w-64 text-xs">
            A real ticker. If VALOR has never seen it, the profile, the facts and the
            price are downloaded first.
          </div>
        </Tooltip.Content>
      </Tooltip>

      <Button isPending={running} onPress={() => void handleValue()} size="sm" variant="primary">
        {running ? "Valuing" : "Value"}
      </Button>

      {error ? (
        <Chip color="danger" size="sm" variant="soft">
          {error}
        </Chip>
      ) : null}

      <Button
        aria-label="Toggle colour theme"
        isIconOnly
        onPress={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
        size="sm"
        variant="ghost"
      >
        <Icon name={resolvedTheme === "dark" ? "sun" : "moon"} size={16} />
      </Button>

      {running ? (
        <div aria-live="polite" className="basis-full space-y-1.5 pt-1" role="status">
          <div
            aria-label={`Processing ${ticker} valuation`}
            aria-valuetext="In progress"
            className="valor-ticker-progress"
            role="progressbar"
          >
            <span className="valor-ticker-progress__indicator" />
          </div>
          <span className="block text-xs text-muted">
            Resolving {ticker} and preparing valuation…
          </span>
        </div>
      ) : null}
    </div>
  );
}
