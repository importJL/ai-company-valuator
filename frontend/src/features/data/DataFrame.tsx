import {
  Chip,
  InputGroup,
  Table,
  Typography,
} from "@heroui/react";
import { useMemo, useState } from "react";

import { Icon } from "@/components/ui/Icon";
import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { useDataStats, useDatasets, useStoredCompanies } from "@/hooks/useValorData";
import { bytes, number } from "@/lib/format";

/**
 * Data Catalog — the local database, browsable.
 *
 * Everything the ingestion pipeline has stored is reachable from here: the
 * companies it resolved, the facts it normalised, the reference datasets it
 * parsed and the bulk artefacts it streamed. This is the "easier access" half
 * of the data layer (PRD FR-1.3).
 */
export function DataFrame() {
  const [query, setQuery] = useState("");
  const { data: stats, isLoading: statsLoading } = useDataStats();
  const { data: companies, isLoading: companiesLoading } = useStoredCompanies(query);
  const { data: datasets } = useDatasets();

  const tables = useMemo(
    () =>
      Object.entries(stats?.tables ?? {})
        .filter(([, count]) => count > 0)
        .sort((a, b) => b[1] - a[1]),
    [stats],
  );

  if (statsLoading || companiesLoading) {
    return <LoadingPanel label="Reading the local database…" />;
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatTile
          hint={`schema v${stats?.schema_version ?? "?"}`}
          label="Companies"
          value={number(stats?.companies, 0)}
        />
        <StatTile
          hint="one row per concept and period"
          label="Financial facts"
          value={number(stats?.facts, 0)}
        />
        <StatTile
          hint="ERP, betas, ESG, factors"
          label="Reference rows"
          value={number(stats?.reference_rows, 0)}
        />
        <StatTile
          hint="prices, curves, FX, crypto"
          label="Market inputs"
          value={number(stats?.market.market_inputs, 0)}
        />
        <StatTile
          hint="GDP, carbon, macro"
          label="Macro series"
          value={number(stats?.market.macro_series, 0)}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <SectionCard
          actions={
            <InputGroup className="w-56">
              <InputGroup.Prefix>
                <Icon name="search" size={15} />
              </InputGroup.Prefix>
              <InputGroup.Input
                aria-label="Search companies"
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search name or ticker"
                value={query}
              />
            </InputGroup>
          }
          description="Companies resolved from the SEC ticker map and the submissions API."
          title="Stored companies"
        >
          {(companies?.companies.length ?? 0) === 0 ? (
            <EmptyState
              description="Run a sync from the Source Health frame to populate the database."
              icon="sources"
              title="No companies stored yet"
            />
          ) : (
            <Table>
              <Table.ScrollContainer>
                <Table.Content aria-label="Stored companies" className="min-w-[620px]">
                  <Table.Header>
                    <Table.Column isRowHeader>Name</Table.Column>
                    <Table.Column>Ticker</Table.Column>
                    <Table.Column>CIK</Table.Column>
                    <Table.Column>Sector</Table.Column>
                    <Table.Column>Retrieved</Table.Column>
                  </Table.Header>
                  <Table.Body>
                    {(companies?.companies ?? []).slice(0, 60).map((company) => (
                      <Table.Row key={company.id}>
                        <Table.Cell className="font-medium">{company.name}</Table.Cell>
                        <Table.Cell className="font-mono text-xs">
                          {company.ticker ?? "—"}
                        </Table.Cell>
                        <Table.Cell className="font-mono text-[11px] text-muted">
                          {company.cik ?? "—"}
                        </Table.Cell>
                        <Table.Cell className="text-xs">{company.sector ?? "—"}</Table.Cell>
                        <Table.Cell className="text-xs text-muted">
                          {company.retrieved_at
                            ? new Date(company.retrieved_at).toLocaleDateString()
                            : "—"}
                        </Table.Cell>
                      </Table.Row>
                    ))}
                  </Table.Body>
                </Table.Content>
              </Table.ScrollContainer>
            </Table>
          )}
          {(companies?.count ?? 0) > 60 ? (
            <p className="mt-2 text-xs text-muted">
              Showing the first 60 of {companies?.count} — narrow the search to see more.
            </p>
          ) : null}
        </SectionCard>

        <div className="space-y-4">
          <SectionCard
            description="Row counts per table in the local DuckDB file."
            title="Database contents"
          >
            <ul className="space-y-2">
              {tables.map(([table, count]) => (
                <li className="flex items-center justify-between gap-3 text-sm" key={table}>
                  <span className="font-mono text-xs text-muted">{table}</span>
                  <span className="font-medium tabular-nums">{count.toLocaleString()}</span>
                </li>
              ))}
            </ul>
          </SectionCard>

          <SectionCard
            description="Bulk archives streamed into the cold tier."
            title="Datasets"
          >
            {(datasets?.datasets.length ?? 0) === 0 ? (
              <p className="text-sm text-muted">
                No bulk artefacts yet — the nightly job streams the SEC archives here.
              </p>
            ) : (
              <ul className="space-y-2">
                {(datasets?.datasets ?? []).map((dataset) => (
                  <li className="border-b border-border pb-2 last:border-0" key={dataset.id}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs">{dataset.source_id}</span>
                      <Chip size="sm" variant="soft">
                        {dataset.format}
                      </Chip>
                    </div>
                    <p className="mt-0.5 text-xs text-muted">
                      {bytes(dataset.bytes)} · hash{" "}
                      <span className="font-mono">{dataset.content_hash ?? "—"}</span>
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>

          <SectionCard
            description="How the local store relates to the PRD's production topology."
            title="Storage"
          >
            <Typography className="text-sm text-muted" type="body-sm">
              In production the same schema runs on <strong>Postgres</strong> for the
              provenance and audit tables, with <strong>DuckDB + Parquet</strong> behind
              the cold tier and <strong>Redis</strong> in front of the hot and warm
              tiers. Locally a single DuckDB file plays all three roles, so the
              application code is identical in both deployments.
            </Typography>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
