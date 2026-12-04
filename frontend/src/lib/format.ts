/** Formatting helpers shared by every frame. */

const compactCurrency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 2,
});

const plainCurrency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

/** `USD 1.68B` — the headline format used across the dashboard. */
export function money(value: number | null | undefined, currency = "USD"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const amount = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(value);
  return amount;
}

export function moneyExact(value: number | null | undefined, currency = "USD"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return plainCurrency.format(value).replace("$", `${currency} `);
}

export function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function number(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export function latency(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms.toFixed(0)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function bytes(value: number | null | undefined): string {
  if (!value) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let index = 0;
  let size = value;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

/** Human label for a method id: `dcf_enterprise` → `DCF Enterprise`. */
export function methodLabel(method: string): string {
  const known: Record<string, string> = {
    dcf_enterprise: "Enterprise DCF",
    dcf_equity: "Equity DCF",
    ddm: "DDM",
    rim: "RIM / EVA",
    trading_comps: "Trading Comps",
    precedent_txns: "Precedent Txns",
    book_value: "Book Value",
    adjusted_nav: "Adjusted NAV",
    replacement_cost: "Replacement Cost",
    first_chicago: "First Chicago",
    vc_method: "VC Method",
    monte_carlo_dcf: "Monte Carlo DCF",
  };
  if (known[method]) return known[method];
  return method
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function confidenceBand(score: number): "success" | "warning" | "danger" | "default" {
  if (score >= 0.75) return "success";
  if (score >= 0.55) return "warning";
  if (score >= 0.35) return "default";
  return "danger";
}

export function confidenceLabel(score: number): string {
  if (score >= 0.75) return "High";
  if (score >= 0.55) return "Moderate";
  if (score >= 0.35) return "Low";
  return "Indicative only";
}

export { compactCurrency };
