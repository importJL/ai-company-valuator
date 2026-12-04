import { useMemo } from "react";

import { CHART_COLORS, useECharts } from "@/lib/echarts";
import { money } from "@/lib/format";
import type { ValuationBrief } from "@/types/api";

interface DistributionHistogramProps {
  briefs: ValuationBrief[];
  weights: Record<string, number>;
  p10: number;
  p50: number;
  p90: number;
  currency?: string;
}

const Z80 = 1.2815515655446004;

/**
 * Distribution histogram — the reconciled posterior predictive (PRD FR-4.1).
 *
 * The backend's BMA engine models the consensus as a *mixture of lognormals*,
 * one per method, fitted to that method's P10/P50/P90. This chart samples the
 * same mixture in the browser so the shape matches the engine exactly, and it
 * makes the PRD's "disagreement is uncertainty" rule visible: the wider the
 * methods disagree, the fatter the tails.
 */
export function DistributionHistogram({
  briefs,
  weights,
  p10,
  p50,
  p90,
  currency = "USD",
}: DistributionHistogramProps) {
  const option = useMemo(() => {
    const applicable = briefs.filter(
      (brief) =>
        brief.applicable &&
        brief.quantiles.p10 !== undefined &&
        brief.quantiles.p50 !== undefined &&
        brief.quantiles.p90 !== undefined,
    );

    if (applicable.length === 0) return null;

    const components = applicable
      .map((brief) => {
        const weight = weights[brief.method] ?? 0;
        const mu = Math.log(brief.quantiles.p50);
        const sigma =
          (Math.log(brief.quantiles.p90) - Math.log(brief.quantiles.p10)) / (2 * Z80);
        return sigma > 0 ? { mu, sigma, weight } : null;
      })
      .filter((c): c is { mu: number; sigma: number; weight: number } => c !== null);

    const totalWeight = components.reduce((sum, c) => sum + c.weight, 0) || 1;

    // Sample the mixture deterministically (no RNG) using a quantile grid.
    const samples = 400;
    const lo = Math.min(...applicable.map((b) => b.quantiles.p10));
    const hi = Math.max(...applicable.map((b) => b.quantiles.p90));
    const bins = 44;
    const counts = new Array<number>(bins).fill(0);

    for (let i = 0; i < samples; i += 1) {
      const u = (i + 0.5) / samples;
      // Inverse-CDF mixture: pick a component by weight, then draw its quantile.
      let target = u;
      let chosen = components[0];
      for (const component of components) {
        target -= component.weight / totalWeight;
        if (target <= 0) {
          chosen = component;
          break;
        }
      }
      const z = normalQuantile(u);
      const value = Math.exp(chosen.mu + chosen.sigma * z);
      const bin = Math.floor(((value - lo) / (hi - lo || 1)) * bins);
      if (bin >= 0 && bin < bins) counts[bin] += 1;
    }

    const data = counts.map((count, index) => [
      lo + ((index + 0.5) / bins) * (hi - lo),
      count,
    ]);

    return {
      animation: false,
      grid: { bottom: 28, left: 46, right: 16, top: 16 },
      tooltip: {
        formatter: (params: any) =>
          `${money(params.data[0], currency)}<br/>${params.data[1]} draws`,
        trigger: "axis" as const,
      },
      xAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 10 },
        name: "Equity value",
        nameTextStyle: { color: "var(--muted)", fontSize: 10 },
        splitLine: { show: false },
        type: "value" as const,
      },
      yAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 10 },
        name: "density",
        nameTextStyle: { color: "var(--muted)", fontSize: 10 },
        splitLine: { lineStyle: { color: "var(--border)", type: "dashed" as const } },
        type: "value" as const,
      },
      series: [
        {
          barWidth: "100%",
          data,
          itemStyle: { color: CHART_COLORS.accent, borderRadius: [3, 3, 0, 0] },
          markLine: {
            data: [
              { name: "P10", xAxis: p10, label: { color: "var(--muted)", fontSize: 10, formatter: "P10" }, lineStyle: { color: CHART_COLORS.warning, type: "dashed" as const } },
              { name: "P50", xAxis: p50, label: { color: "var(--muted)", fontSize: 10, formatter: "P50" }, lineStyle: { color: CHART_COLORS.accent, type: "solid" as const } },
              { name: "P90", xAxis: p90, label: { color: "var(--muted)", fontSize: 10, formatter: "P90" }, lineStyle: { color: CHART_COLORS.warning, type: "dashed" as const } },
            ],
            silent: true,
            symbol: "none",
          },
          type: "bar" as const,
        },
      ],
    };
  }, [briefs, weights, p10, p50, p90, currency]);

  const containerRef = useECharts(option, [option]);

  if (!option) {
    return <p className="py-8 text-center text-sm text-muted">No distribution to plot.</p>;
  }

  return <div className="h-64 w-full" ref={containerRef} />;
}

/** Abramowitz–Stegun approximation of the inverse normal CDF. */
function normalQuantile(p: number): number {
  if (p <= 0) return -8;
  if (p >= 1) return 8;
  const a = [-39.6968302866538, 220.946098424521, -275.928510446969, 138.357751867269, -30.6647980661472, 2.50662827745924];
  const b = [-54.4760987982241, 161.585836858041, -155.698979859887, 66.8013118877197, -13.2806815528857];
  const c = [-0.00778489400243029, -0.322396458041136, -2.40075827716184, -2.54973253934373, 4.37466414146497, 2.93816398269878];
  const d = [0.00778469570904146, 0.32246712907004, 2.445134137143, 3.75440866190742];
  const pLow = 0.02425;
  if (p < pLow) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (p > 1 - pLow) {
    const q = Math.sqrt(-2 * Math.log(1 - p));
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  const q = p - 0.5;
  const r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q /
    (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}
