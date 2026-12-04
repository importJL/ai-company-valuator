import { useMemo } from "react";

import { methodLabel, money } from "@/lib/format";
import type { FootballFieldEntry } from "@/types/api";

interface FootballFieldChartProps {
  entries: FootballFieldEntry[];
  consolidated?: Record<string, number>;
  currency?: string;
  selected?: string | null;
  onSelect?: (method: string) => void;
}

/**
 * Football field — the headline chart of the dashboard (PRD FR-4.1).
 *
 * One horizontal bar per method showing its P10–P90 range with the P50 marker;
 * the consolidated P10–P90 band is drawn as a vertical overlay so the reader
 * can see at a glance whether a method sits inside or outside the consensus.
 */
export function FootballFieldChart({
  entries,
  consolidated,
  currency = "USD",
  selected,
  onSelect,
}: FootballFieldChartProps) {
  const applicable = useMemo(
    () => entries.filter((entry) => entry.applicable && entry.high > 0),
    [entries],
  );

  if (applicable.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-muted">
        No applicable method produced a range.
      </p>
    );
  }

  const min = Math.min(...applicable.map((entry) => entry.low));
  const max = Math.max(...applicable.map((entry) => entry.high));
  const pad = (max - min) * 0.08 || max * 0.1 || 1;
  const domainMin = Math.max(0, min - pad);
  const domainMax = max + pad;
  const span = domainMax - domainMin || 1;

  const width = 1000;
  const rowHeight = 34;
  const height = applicable.length * rowHeight + 48;
  const chartLeft = 190;
  const chartRight = width - 24;

  const scale = (value: number) =>
    chartLeft + ((value - domainMin) / span) * (chartRight - chartLeft);

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => domainMin + t * span);

  const bandLow = consolidated?.p10;
  const bandHigh = consolidated?.p90;

  return (
    <svg
      aria-label="Football field chart"
      className="h-auto w-full"
      role="img"
      viewBox={`0 0 ${width} ${height}`}
    >
      {ticks.map((tick) => (
        <g key={tick}>
          <line
            stroke="var(--border)"
            strokeDasharray="3 3"
            x1={scale(tick)}
            x2={scale(tick)}
            y1={28}
            y2={height - 20}
          />
          <text
            fill="var(--muted)"
            fontSize="11"
            textAnchor="middle"
            x={scale(tick)}
            y={height - 6}
          >
            {money(tick, currency)}
          </text>
        </g>
      ))}

      {bandLow !== undefined && bandHigh !== undefined ? (
        <rect
          fill="var(--accent-soft)"
          height={height - 48}
          opacity={0.55}
          width={Math.max(2, scale(bandHigh) - scale(bandLow))}
          x={scale(bandLow)}
          y={28}
        />
      ) : null}

      {applicable.map((entry, index) => {
        const y = 34 + index * rowHeight;
        const isSelected = selected === entry.method;
        return (
          <g
            className="cursor-pointer"
            key={entry.method}
            onClick={() => onSelect?.(entry.method)}
          >
            <text
              fill={isSelected ? "var(--accent)" : "var(--foreground)"}
              fontSize="12"
              fontWeight={isSelected ? 600 : 400}
              textAnchor="end"
              x={chartLeft - 12}
              y={y + 12}
            >
              {methodLabel(entry.method)}
            </text>
            <rect
              fill={isSelected ? "var(--accent)" : "var(--default)"}
              height="14"
              rx="7"
              width={Math.max(3, scale(entry.high) - scale(entry.low))}
              x={scale(entry.low)}
              y={y}
            />
            <circle
              cx={scale(entry.point)}
              cy={y + 7}
              fill="var(--accent)"
              r="4"
            />
            <text
              fill="var(--muted)"
              fontSize="10"
              textAnchor="start"
              x={scale(entry.high) + 6}
              y={y + 11}
            >
              {money(entry.point, currency)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
