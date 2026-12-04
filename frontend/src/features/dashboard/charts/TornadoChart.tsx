import { useMemo } from "react";

import { CHART_COLORS, useECharts } from "@/lib/echarts";
import { percent } from "@/lib/format";
import type { Sensitivity } from "@/types/api";

interface TornadoChartProps {
  sensitivities: Sensitivity[];
  method: string;
}

/**
 * Tornado chart — driver elasticities (PRD FR-2.3, FR-4.1).
 *
 * Each bar is ∂V/∂x for one driver: how much the valuation moves for a 5 %
 * shock in that driver. Sorted by absolute elasticity, the classic tornado
 * shape.
 */
export function TornadoChart({ sensitivities, method }: TornadoChartProps) {
  const option = useMemo(() => {
    if (sensitivities.length === 0) return null;

    const rows = [...sensitivities].sort((a, b) => Math.abs(b.elasticity) - Math.abs(a.elasticity));
    const names = rows.map((row) => row.driver);
    const values = rows.map((row) => row.elasticity);

    return {
      animation: false,
      grid: { bottom: 24, left: 96, right: 28, top: 10 },
      tooltip: {
        formatter: (params: any) =>
          `${params.name}<br/>elasticity ${percent(params.data)}`,
        trigger: "axis" as const,
      },
      xAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 10, formatter: (value: number) => `${(value * 100).toFixed(0)}%` },
        splitLine: { lineStyle: { color: "var(--border)", type: "dashed" as const } },
        type: "value" as const,
      },
      yAxis: {
        axisLabel: { color: "var(--muted)", fontSize: 11 },
        data: names,
        inverse: true,
        type: "category" as const,
      },
      series: [
        {
          barWidth: "58%",
          data: values.map((value) => ({
            itemStyle: { color: value >= 0 ? CHART_COLORS.accent : CHART_COLORS.danger },
            value,
          })),
          label: {
            color: "var(--muted)",
            fontSize: 10,
            formatter: (params: any) => percent(params.data.value, 0),
            position: "right" as const,
          },
          type: "bar" as const,
        },
      ],
    };
  }, [sensitivities]);

  const containerRef = useECharts(option, [option]);

  if (!option) {
    return (
      <p className="py-8 text-center text-sm text-muted">
        This method does not publish driver elasticities.
      </p>
    );
  }

  return (
    <div>
      <div className="h-64 w-full" ref={containerRef} />
      <p className="mt-2 text-xs text-muted">
        Elasticity of the {method} value to a 5 % shock in each driver.
      </p>
    </div>
  );
}
