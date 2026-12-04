import { Card, CardContent, Chip, Tooltip, Typography } from "@heroui/react";
import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/Icon";

interface StatTileProps {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "default" | "accent" | "success" | "warning" | "danger";
  icon?: IconName;
  tooltip?: string;
}

/**
 * KPI tile — the primary dashboard unit (PRD FR-4.1).
 *
 * Uses HeroUI semantic variants only: colour never carries meaning on its own,
 * the label always states what the number is.
 */
export function StatTile({ label, value, hint, tone = "default", icon, tooltip }: StatTileProps) {
  const toneClass = {
    default: "text-foreground",
    accent: "text-accent",
    success: "text-success",
    warning: "text-warning",
    danger: "text-danger",
  }[tone];

  const body = (
    <Card className="h-full" variant="tertiary">
      <CardContent className="flex items-start justify-between gap-3 px-4 py-3">
        <div className="min-w-0">
          <Typography className="valor-kpi-label" type="body-xs">
            {label}
          </Typography>
          <div className={`valor-kpi-value ${toneClass}`}>{value}</div>
          {hint ? (
            <Typography className="mt-1 truncate text-xs text-muted" type="body-xs">
              {hint}
            </Typography>
          ) : null}
        </div>
        {icon ? (
          <span className="rounded-md bg-default p-2 text-muted">
            <Icon name={icon} size={16} />
          </span>
        ) : null}
      </CardContent>
    </Card>
  );

  if (!tooltip) return body;

  return (
    <Tooltip>
      <Tooltip.Trigger>
        <span className="block h-full">{body}</span>
      </Tooltip.Trigger>
      <Tooltip.Content>
        <div className="max-w-64 text-xs">
          <Chip color="accent" size="sm" variant="soft">
            {label}
          </Chip>
          <p className="mt-1.5">{tooltip}</p>
        </div>
      </Tooltip.Content>
    </Tooltip>
  );
}
