import { Button, Card, CardContent, Spinner, Typography } from "@heroui/react";
import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/Icon";

interface EmptyStateProps {
  title: string;
  description?: ReactNode;
  icon?: IconName;
  action?: { label: string; onPress: () => void };
}

/** The standard "nothing here yet" panel used by every frame. */
export function EmptyState({ title, description, icon = "info", action }: EmptyStateProps) {
  return (
    <Card variant="tertiary">
      <CardContent className="flex flex-col items-center gap-3 px-6 py-10 text-center">
        <span className="rounded-full bg-default p-3 text-muted">
          <Icon name={icon} size={22} />
        </span>
        <Typography className="font-semibold" type="h4">
          {title}
        </Typography>
        {description ? (
          <Typography className="max-w-md text-sm text-muted" type="body-sm">
            {description}
          </Typography>
        ) : null}
        {action ? (
          <Button onPress={action.onPress} size="sm" variant="secondary">
            {action.label}
          </Button>
        ) : null}
      </CardContent>
    </Card>
  );
}

interface LoadingPanelProps {
  label?: string;
}

/** Loading panel — a spinner inside a card, matching the design system's rhythm. */
export function LoadingPanel({ label = "Loading…" }: LoadingPanelProps) {
  return (
    <Card variant="tertiary">
      <CardContent className="flex items-center justify-center gap-3 px-6 py-10 text-muted">
        <Spinner size="sm" />
        <Typography type="body-sm">{label}</Typography>
      </CardContent>
    </Card>
  );
}
