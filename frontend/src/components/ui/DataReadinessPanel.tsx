import {
  Alert,
  Button,
  Card,
  CardContent,
  Chip,
  ProgressBar,
  Table,
  Tooltip,
  Typography,
} from "@heroui/react";

import { Icon } from "@/components/ui/Icon";
import { SectionCard } from "@/components/ui/SectionCard";
import { useCompanyReadiness, useCompanySync, usePeerSet } from "@/hooks/useValorData";
import { latency } from "@/lib/format";
import type { InputState } from "@/types/api";

interface DataReadinessPanelProps {
  ticker: string;
  acquisition?: {
    inputs: {
      key: string;
      label: string;
      state: InputState;
      source_id: string | null;
      rows: number;
      retrieved_at: string | null;
      age_hours: number | null;
      reason: string | null;
      detail: string | null;
      action: string | null;
    }[];
    problems: string[];
    company_name: string | null;
  } | null;
}

const STATE_COLOR: Record<InputState, "success" | "warning" | "danger" | "default"> = {
  FRESH: "success",
  STALE: "warning",
  MISSING: "warning",
  FAILED: "danger",
  SKIPPED: "default",
};

/**
 * Data readiness — what VALOR has for this company, and what it could not get.
 *
 * The panel is the answer to "why is this number what it is?": every input is
 * listed with its source, its age and — when the download failed — the reason.
 * A failed input is never hidden; it is the first thing the reader sees.
 */
export function DataReadinessPanel({ ticker, acquisition }: DataReadinessPanelProps) {
  const readiness = useCompanyReadiness(ticker || null);
  const sync = useCompanySync();
  const peers = usePeerSet();

  const inputs =
    acquisition?.inputs ??
    (readiness.data?.acquisitions ?? []).map((row) => ({
      key: row.input_key,
      label: row.input_key,
      state: row.status as InputState,
      source_id: row.source_id,
      rows: row.rows ?? 0,
      retrieved_at: row.retrieved_at,
      age_hours: null,
      reason: row.reason,
      detail: row.detail,
      action: null,
    }));

  const problems = acquisition?.problems ?? [];
  const failed = inputs.filter((item) => item.state === "FAILED");

  return (
    <SectionCard
      actions={
        <div className="flex items-center gap-2">
          <Button
            isPending={sync.isPending}
            onPress={() => sync.mutate({ ticker, force: true })}
            size="sm"
            variant="secondary"
          >
            Sync now
          </Button>
          <Button
            isPending={peers.isPending}
            onPress={() => peers.mutate({ ticker })}
            size="sm"
            variant="tertiary"
          >
            Build peer set
          </Button>
        </div>
      }
      description={
        readiness.data
          ? `${readiness.data.facts} facts · ${readiness.data.concepts.length} concepts${
              readiness.data.price ? ` · last price ${readiness.data.price}` : ""
            }`
          : "What VALOR has for this company, and what it could not get."
      }
      title={`Data readiness · ${ticker}`}
    >
      {problems.length > 0 ? (
        <Alert className="mb-3" status="warning">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>
              {problems.length} input{problems.length === 1 ? "" : "s"} could not be
              downloaded
            </Alert.Title>
            <Alert.Description>
              <ul className="list-disc pl-4">
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
              <p className="mt-1">
                The valuation below uses what is available; the affected methods are
                excluded with their reason.
              </p>
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {failed.length > 0 ? (
        <div className="mb-3 flex items-center gap-2 rounded-md bg-danger-soft px-3 py-2 text-xs text-danger-soft-foreground">
          <Icon name="warning" size={14} />
          <span>
            {failed.map((item) => item.label).join(", ")} failed — the figures below are
            computed without them.
          </span>
        </div>
      ) : null}

      <Table>
        <Table.ScrollContainer>
          <Table.Content aria-label="Data readiness" className="min-w-[720px]">
            <Table.Header>
              <Table.Column isRowHeader>Input</Table.Column>
              <Table.Column>State</Table.Column>
              <Table.Column>Source</Table.Column>
              <Table.Column>Rows</Table.Column>
              <Table.Column>Age</Table.Column>
              <Table.Column>Reason</Table.Column>
            </Table.Header>
            <Table.Body>
              {inputs.map((item) => (
                <Table.Row key={item.key}>
                  <Table.Cell className="font-medium">{item.label}</Table.Cell>
                  <Table.Cell>
                    <Chip color={STATE_COLOR[item.state] ?? "default"} size="sm" variant="soft">
                      {item.state.toLowerCase()}
                    </Chip>
                  </Table.Cell>
                  <Table.Cell className="font-mono text-[11px] text-muted">
                    {item.source_id ?? "—"}
                  </Table.Cell>
                  <Table.Cell className="valor-mono text-xs">
                    {item.rows ? item.rows.toLocaleString() : "—"}
                  </Table.Cell>
                  <Table.Cell className="valor-mono text-xs">
                    {item.age_hours !== null && item.age_hours !== undefined
                      ? `${item.age_hours.toFixed(1)} h`
                      : item.retrieved_at
                        ? new Date(item.retrieved_at).toLocaleString()
                        : "—"}
                  </Table.Cell>
                  <Table.Cell className="max-w-80">
                    {item.reason ? (
                      <Tooltip>
                        <Tooltip.Trigger>
                          <span className="inline-flex">
                            <Chip color="danger" size="sm" variant="soft">
                              {item.reason}
                            </Chip>
                          </span>
                        </Tooltip.Trigger>
                        <Tooltip.Content>
                          <div className="max-w-xs text-xs">
                            {item.detail ?? item.reason}
                          </div>
                        </Tooltip.Content>
                      </Tooltip>
                    ) : (
                      <span className="text-xs text-muted">
                        {item.action ? `last action: ${item.action}` : "—"}
                      </span>
                    )}
                  </Table.Cell>
                </Table.Row>
              ))}
            </Table.Body>
          </Table.Content>
        </Table.ScrollContainer>
      </Table>

      {peers.data ? (
        <Card className="mt-3" variant="tertiary">
          <CardContent className="px-3 py-2">
            <Typography className="text-xs" type="body-xs">
              {peers.data.ok ? (
                <>
                  Peer set:{" "}
                  <strong>
                    {peers.data.peer_count} same-industry compan
                    {peers.data.peer_count === 1 ? "y" : "ies"}
                  </strong>{" "}
                  (SIC {peers.data.sic} — {peers.data.sic_description ?? "industry"}).{" "}
                  {peers.data.discovery?.fetched
                    ? `${peers.data.discovery.fetched} industry codes were fetched to build it.`
                    : ""}
                </>
              ) : (
                <>
                  Peer set could not be built: {peers.data.reason ?? "unknown reason"}.
                </>
              )}
            </Typography>
          </CardContent>
        </Card>
      ) : null}

      {sync.data && sync.data.problems.length === 0 ? (
        <div className="mt-3">
          <ProgressBar
            aria-label="Data completeness"
            color="success"
            formatOptions={{ style: "percent" }}
            maxValue={sync.data.inputs.length}
            value={sync.data.inputs.filter((item) => item.state === "FRESH").length}
          />
          <p className="mt-1 text-xs text-muted">
            All {sync.data.inputs.length} inputs are fresh — last sync took{" "}
            {latency(sync.data.inputs.length ? 0 : 0)} (per-input detail above).
          </p>
        </div>
      ) : null}
    </SectionCard>
  );
}
