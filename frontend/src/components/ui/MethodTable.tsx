import { Chip, Table, Typography } from "@heroui/react";

import { ProvenanceChip } from "@/components/ui/ProvenanceChip";
import { methodLabel, money, percent } from "@/lib/format";
import type { ValuationBrief } from "@/types/api";

interface MethodTableProps {
  briefs: ValuationBrief[];
  weights?: Record<string, number>;
  onSelect?: (method: string) => void;
  selected?: string | null;
  showProvenance?: boolean;
}

/**
 * The method table — the "no silent exclusions" surface (PRD B12 principle 1).
 *
 * Excluded methods stay in the table with their reason; they are never dropped.
 */
export function MethodTable({
  briefs,
  weights,
  onSelect,
  selected,
  showProvenance = true,
}: MethodTableProps) {
  const ordered = [...briefs].sort((a, b) => {
    if (a.applicable !== b.applicable) return a.applicable ? -1 : 1;
    return (weights?.[b.method] ?? 0) - (weights?.[a.method] ?? 0);
  });

  return (
    <Table>
      <Table.ScrollContainer>
        <Table.Content aria-label="Valuation methods" className="min-w-[720px]">
          <Table.Header>
            <Table.Column isRowHeader>Method</Table.Column>
            <Table.Column>Family</Table.Column>
            <Table.Column>P10</Table.Column>
            <Table.Column>P50</Table.Column>
            <Table.Column>P90</Table.Column>
            <Table.Column>Weight</Table.Column>
            <Table.Column>Quality</Table.Column>
            <Table.Column>Status</Table.Column>
            {showProvenance ? <Table.Column>Source</Table.Column> : null}
          </Table.Header>
          <Table.Body>
            {ordered.map((brief) => {
              const weight = weights?.[brief.method];
              return (
                <Table.Row
                  key={brief.method}
                  className={selected === brief.method ? "bg-accent-soft" : undefined}
                  onAction={() => onSelect?.(brief.method)}
                >
                  <Table.Cell>
                    <button
                      className="text-left font-medium hover:text-accent"
                      onClick={() => onSelect?.(brief.method)}
                      type="button"
                    >
                      {methodLabel(brief.method)}
                    </button>
                  </Table.Cell>
                  <Table.Cell>
                    <Chip size="sm" variant="soft">
                      {brief.family}
                    </Chip>
                  </Table.Cell>
                  <Table.Cell className="valor-mono">
                    {brief.applicable ? money(brief.quantiles.p10) : "—"}
                  </Table.Cell>
                  <Table.Cell className="valor-mono font-medium">
                    {brief.applicable ? money(brief.quantiles.p50) : "—"}
                  </Table.Cell>
                  <Table.Cell className="valor-mono">
                    {brief.applicable ? money(brief.quantiles.p90) : "—"}
                  </Table.Cell>
                  <Table.Cell className="valor-mono">
                    {weight === undefined ? "—" : percent(weight, 1)}
                  </Table.Cell>
                  <Table.Cell className="valor-mono">
                    {brief.applicable ? percent(brief.data_quality, 0) : "—"}
                  </Table.Cell>
                  <Table.Cell>
                    {brief.applicable ? (
                      <Chip color="success" size="sm" variant="soft">
                        included
                      </Chip>
                    ) : (
                      <Chip color="warning" size="sm" variant="soft">
                        excluded
                      </Chip>
                    )}
                  </Table.Cell>
                  {showProvenance ? (
                    <Table.Cell>
                      <ProvenanceChip provenance={brief.provenance_detail?.[0]} />
                    </Table.Cell>
                  ) : null}
                </Table.Row>
              );
            })}
          </Table.Body>
        </Table.Content>
      </Table.ScrollContainer>
      {ordered.some((brief) => !brief.applicable) ? (
        <div className="border-t border-border px-4 py-3">
          <Typography className="text-xs font-medium" type="body-xs">
            Excluded methods and their reasons
          </Typography>
          <ul className="mt-1 space-y-1">
            {ordered
              .filter((brief) => !brief.applicable)
              .map((brief) => (
                <li className="text-xs text-muted" key={brief.method}>
                  <span className="font-medium text-foreground">
                    {methodLabel(brief.method)}
                  </span>{" "}
                  — {brief.exclusion_reason}
                </li>
              ))}
          </ul>
        </div>
      ) : null}
    </Table>
  );
}
