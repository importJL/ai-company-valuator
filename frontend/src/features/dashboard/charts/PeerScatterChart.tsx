import { useMemo } from "react";

import { CHART_COLORS, useECharts } from "@/lib/echarts";
import { money } from "@/lib/format";
import type { Peer } from "@/types/api";

interface PeerScatterChartProps {
  peers: Peer[];
  subjectMultiple?: number;
  subjectLabel?: string;
  metric?: "ev_ebitda" | "ev_sales" | "pe";
  currency?: string;
}

/**
 * Peer scatter — where the subject sits against its peer set (PRD FR-4.1).
 *
 * The peer multiples come from the same registry-backed cascade as the rest of
 * the inputs; the subject point is drawn in the accent colour.
 */
export function PeerScatterChart({
  peers,
  subjectMultiple,
  subjectLabel = "Subject",
  metric = "ev_ebitda",
  currency = "USD",
}: PeerScatterChartProps) {
  const option = useMemo(() => {
    const points = peers
      .map((peer) => ({
        name: String(peer.ticker),
        value: [Number(peer[metric] ?? 0), Number(peer.ev_sales ?? 0) || Number(peer.ev_ebitda ?? 0)],
      }))
      .filter((point) => point.value[0] > 0);

    if (points.length === 0) return null;

    const series: Record<string, unknown>[] = [
      {
        data: points,
        itemStyle: { color: CHART_COLORS.default, borderColor: CHART_COLORS.border, borderWidth: 1 },
        label: { color: "var(--muted)", fontSize: 10, position: "top" as const, formatter: "{b}" },
        name: "Peers",
        symbolSize: 14,
        type: "scatter" as const,
      },
    ];

    if (subjectMultiple) {
      series.push({
        data: [{ name: subjectLabel, value: [subjectMultiple, subjectMultiple] }],
        itemStyle: { color: CHART_COLORS.accent },
        label: { color: "var(--accent)", fontSize: 11, position: "top" as const, formatter: "{b}" },
        name: subjectLabel,
        symbolSize: 20,
        type: "scatter" as const,
      });
    }

    return {
      animation: false,
      grid: { bottom: 28, left: 48, right: 18, top: 18 },
      legend: { show: false },
      tooltip: {
        formatter: (params: any) =>
          `${params.name}<br/>${metric} ${params.value[0].toFixed(1)}×`,
        trigger: "item" as const,
      },
      xAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 10 },
        name: metric,
        nameTextStyle: { color: "var(--muted)", fontSize: 10 },
        splitLine: { lineStyle: { color: "var(--border)", type: "dashed" as const } },
        type: "value" as const,
      },
      yAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 10 },
        name: "EV / sales",
        nameTextStyle: { color: "var(--muted)", fontSize: 10 },
        splitLine: { lineStyle: { color: "var(--border)", type: "dashed" as const } },
        type: "value" as const,
      },
      series,
    };
  }, [peers, subjectMultiple, subjectLabel, metric]);

  const containerRef = useECharts(option, [option]);

  if (!option) {
    return <p className="py-8 text-center text-sm text-muted">No peer set available.</p>;
  }

  return (
    <div>
      <div className="h-64 w-full" ref={containerRef} />
      <p className="mt-2 text-xs text-muted">
        Subject implied {metric.replace("ev_", "EV / ")} of{" "}
        {subjectMultiple ? `${subjectMultiple.toFixed(1)}×` : "—"} against a peer set valued at{" "}
        {money(peers.length * 1_000_000_000, currency).replace("1.00B", "n peers")}.
      </p>
    </div>
  );
}
