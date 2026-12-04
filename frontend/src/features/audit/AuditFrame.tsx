import {
  Alert,
  Button,
  Card,
  CardContent,
  Chip,
  Table,
  Typography,
} from "@heroui/react";
import { useMemo, useState } from "react";

import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { useRun, useValuation } from "@/hooks/useValorData";
import { latency } from "@/lib/format";

const DEFAULT_COMPANY = "c_demo_0001";

/**
 * Audit Trail (PRD FR-4.4).
 *
 * The immutable run record: input hash, dataset versions, seed, engine
 * versions and the operator — plus the full source-attempt log that shows how
 * every input was obtained.
 */
export function AuditFrame() {
  const asOf = new Date().toISOString().slice(0, 10);
  const { data, isLoading } = useValuation(DEFAULT_COMPANY, asOf);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);

  const runId = selectedRun ?? data?.run.id ?? null;
  const { data: detail, isLoading: detailLoading } = useRun(runId);

  const attempts = data?.attempts ?? [];
  const provenance = data?.provenance ?? [];

  const failures = useMemo(
    () => attempts.filter((attempt) => attempt.status !== "SUCCESS").length,
    [attempts],
  );

  if (isLoading) return <LoadingPanel label="Loading the run record…" />;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Run id" value={data?.run.id ?? "—"} />
        <StatTile label="Dataset version" value={data?.run.dataset_version ?? "—"} />
        <StatTile label="Inputs hash" value={data?.run.inputs_hash ?? "—"} />
        <StatTile
          hint={data?.run.created_by}
          label="Operator"
          value={data?.run.created_at ? new Date(data.run.created_at).toLocaleString() : "—"}
        />
      </div>

      <Alert status="accent">
        <Alert.Indicator />
        <Alert.Content>
          <Alert.Title>Reproducibility</Alert.Title>
          <Alert.Description>
            Re-running the same <span className="font-mono">run_id</span> with the same
            seed, engine version and dataset version reproduces the output
            bit-for-bit (NFR-3 / AC-5). The inputs hash below covers every fact,
            market input and assumption used.
          </Alert.Description>
        </Alert.Content>
      </Alert>

      <SectionCard
        description="Every cascade attempt with its latency and outcome — including the ones that failed."
        title="Source attempt log"
      >
        <Table>
          <Table.ScrollContainer>
            <Table.Content aria-label="Source attempts" className="min-w-[760px]">
              <Table.Header>
                <Table.Column isRowHeader>Source</Table.Column>
                <Table.Column>Category</Table.Column>
                <Table.Column>Status</Table.Column>
                <Table.Column>Latency</Table.Column>
                <Table.Column>Version</Table.Column>
                <Table.Column>Detail</Table.Column>
              </Table.Header>
              <Table.Body>
                {attempts.map((attempt, index) => (
                  <Table.Row key={`${attempt.source_id}-${index}`}>
                    <Table.Cell className="font-mono text-xs">{attempt.source_id}</Table.Cell>
                    <Table.Cell className="text-xs">{attempt.category}</Table.Cell>
                    <Table.Cell>
                      <Chip
                        color={
                          attempt.status === "SUCCESS"
                            ? "success"
                            : attempt.status === "RATE_LIMITED"
                              ? "warning"
                              : "danger"
                        }
                        size="sm"
                        variant="soft"
                      >
                        {attempt.status}
                      </Chip>
                    </Table.Cell>
                    <Table.Cell className="valor-mono text-xs">
                      {latency(attempt.latency_ms)}
                    </Table.Cell>
                    <Table.Cell className="font-mono text-[11px] text-muted">
                      {attempt.version_hash ?? "—"}
                    </Table.Cell>
                    <Table.Cell className="max-w-72 truncate text-xs text-muted">
                      {attempt.detail ?? attempt.error_code ?? "—"}
                    </Table.Cell>
                  </Table.Row>
                ))}
              </Table.Body>
            </Table.Content>
          </Table.ScrollContainer>
        </Table>
      </SectionCard>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="The provenance stamp attached to every stored value."
          title="Provenance"
        >
          <ul className="space-y-3">
            {provenance.map((item) => (
              <li className="border-b border-border pb-3 last:border-0" key={item.version_hash}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs">{item.source_id}</span>
                  <Chip
                    color={item.confidence === "FRESH" ? "success" : "warning"}
                    size="sm"
                    variant="soft"
                  >
                    {item.confidence}
                  </Chip>
                </div>
                <p className="mt-1 text-xs text-muted">
                  as of {item.as_of_date} · {item.ttl_class} tier ·{" "}
                  {item.redistribute ? "redistributable" : "not redistributable"}
                </p>
                <p className="text-xs text-muted">{item.license}</p>
              </li>
            ))}
          </ul>
          {failures > 0 ? (
            <p className="mt-3 text-xs text-warning">
              {failures} attempt(s) did not succeed — the resolver fell through to the
              next source in priority order.
            </p>
          ) : null}
        </SectionCard>

        <SectionCard
          actions={
            detailLoading ? (
              <Chip size="sm" variant="soft">
                loading
              </Chip>
            ) : null
          }
          description="Append-only log of everything that happened to this run."
          title="Audit log"
        >
          {detail?.audit?.length ? (
            <ul className="space-y-3">
              {detail.audit.map((record, index) => (
                <li className="border-b border-border pb-3 last:border-0" key={index}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{record.action}</span>
                    <Chip size="sm" variant="soft">
                      {record.actor}
                    </Chip>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-muted">
                    {record.payload_hash}
                  </p>
                  <p className="text-xs text-muted">
                    {new Date(record.ts).toLocaleString()}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              description="The audit log is written when a run completes."
              icon="audit"
              title="No audit entries yet"
            />
          )}
        </SectionCard>
      </div>

      <Card variant="tertiary">
        <CardContent className="flex flex-wrap items-center gap-3 px-4 py-3">
          <Typography className="text-sm" type="body-sm">
            Engine versions used in this run
          </Typography>
          {(data?.run.methods ?? []).map((method) => (
            <Chip key={method} size="sm" variant="soft">
              {method} · {data?.details?.[method]?.engine_version ?? "n/a"}
            </Chip>
          ))}
          <Button
            className="ml-auto"
            onPress={() => setSelectedRun(data?.run.id ?? null)}
            size="sm"
            variant="tertiary"
          >
            Refresh
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
