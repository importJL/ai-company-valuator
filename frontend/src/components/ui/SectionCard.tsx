import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@heroui/react";
import type { ReactNode } from "react";

interface SectionCardProps {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
}

/**
 * Section card — the frame-level container.
 *
 * HeroUI v3 uses compound components, so the header/description/actions slots
 * are composed rather than configured through a mega-prop (design principle 3).
 */
export function SectionCard({
  title,
  description,
  actions,
  children,
  footer,
  className,
}: SectionCardProps) {
  return (
    <Card className={className}>
      {(title || actions) && (
        <CardHeader className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <CardTitle className="text-base">{title}</CardTitle>
            {description ? (
              <CardDescription className="text-xs text-muted">{description}</CardDescription>
            ) : null}
          </div>
          {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
        </CardHeader>
      )}
      <CardContent className="px-4 pb-4">{children}</CardContent>
      {footer ? (
        <div className="border-t border-border px-4 py-3 text-xs text-muted">{footer}</div>
      ) : null}
    </Card>
  );
}
