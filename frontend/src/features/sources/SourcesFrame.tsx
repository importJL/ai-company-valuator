import {
  Alert,
  Button,
  Chip,
  InputGroup,
  ProgressBar,
  Table,
  Tooltip,
  Typography,
} from "@heroui/react";
import { useMemo, useState } from "react";

import { Icon } from "@/components/ui/Icon";
import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { useSourceHealth, useSources, useSyncSource } from "@/hooks/useValorData";
import { latency, percent } from "@/lib/format";
import { useUiStore } from "@/stores/uiStore";

/**
 * Source Health (PRD FR-5.1).
 *
 * The registry rendered as data, with the *real* operational state on top:
 * success rate, p95 latency, staleness and the last error — all read from the
 * `source_attempts` table in the local database.
 *
 * The credential column answers the question operators actually ask: *what do
 * I have to configure before this source works?*
 */
export function SourcesFrame() {
  const [filter, setFilter] = useState("");
  const { data, isLoading, isError } = useSources();
  const { data: health } = useSourceHealth();
  const sync = useSyncSource();
  const [synced, setSynced] = useState<string | null>(null);
  const setSelectedMethod = useUiStore((state) => state.setSelectedMethod);

  const sources = useMemo(() => {
    const all = data?.sources ?? [];
    const needle = filter.trim().toLowerCase();
    if (!needle) return all;
    return all.filter(
      (source) =>
        source.id.toLowerCase().includes(needle) ||
        source.category.toLowerCase().includes(needle) ||
        source.license.toLowerCase().includes(needle),
    );
  }, [data, filter]);

  const healthBySource = useMemo(() => {
    const map: Record<string, { success_rate: number; p95_latency_ms: number | null }> = {};
    for (const row of health?.sources ?? []) {
      map[row.source_id] = {
        success_rate: row.success_rate,
        p95_latency_ms: row.p95_latency_ms,
      };
    }
    return map;
  }, [health]);

  const stats = useMemo(() => {
    const all = data?.sources ?? [];
    const withHealth = all.filter((source) => (source.health?.attempts ?? 0) > 0);
    const average = withHealth.length
      ? withHealth.reduce((sum, source) => sum + (source.health?.success_rate ?? 0), 0) /
        withHealth.length
      : 0;
    return {
      total: all.length,
      live: all.filter((source) => source.access_method !== "manual_queue").length,
      redistributable: all.filter((source) => source.redistribute).length,
      needingCredentials: all.filter((source) => source.credential.required).length,
      missingCredentials: all.filter(
        (source) => source.credential.required && !source.credential.present,
      ).length,
      average,
    };
  }, [data]);

  if (isLoading) return <LoadingPanel label="Loading the source registry…" />;
  if (isError) {
    return (
      <EmptyState
        description="The registry endpoint is unreachable — is the backend running?"
        icon="warning"
        title="Source registry unavailable"
      />
    );
  }

  const handleSync = (sourceId: string) => {
    sync.mutate({ sourceId, force: true });
    setSynced(sourceId);
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatTile
          hint={`registry ${data?.registry_version}`}
          label="Registered sources"
          value={stats.total}
        />
        <StatTile
          hint="mean success rate over recorded attempts"
          label="Health"
          tone={stats.average > 0.9 ? "success" : stats.average > 0.6 ? "warning" : "default"}
          value={stats.average > 0 ? percent(stats.average, 0) : "—"}
        />
        <StatTile
          hint="may appear in exports (NFR-7)"
          label="Redistributable"
          tone="success"
          value={stats.redistributable}
        />
        <StatTile
          hint="declared User-Agent or an API key"
          label="Need credentials"
          tone={stats.missingCredentials > 0 ? "warning" : "default"}
          value={stats.needingCredentials}
        />
        <StatTile
          hint="manual queue or reserved interface"
          label="Not contacted"
          value={stats.total - stats.live}
        />
      </div>

      {stats.missingCredentials > 0 ? (
        <Alert status="warning">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>
              {stats.missingCredentials} source
              {stats.missingCredentials === 1 ? "" : "s"} need a credential that is not
              set
            </Alert.Title>
            <Alert.Description>
              {data?.sources
                .filter((source) => source.credential.required && !source.credential.present)
                .map((source) => `${source.id} (${source.credential.env})`)
                .join(", ")}{" "}
              — set the environment variable and re-run the sync.
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {sync.isSuccess && synced ? (
        <Alert status={sync.data?.status === "SUCCESS" ? "success" : "warning"}>
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>
              {synced}: {sync.data?.status.toLowerCase()} ·{" "}
              {sync.data?.total_rows.toLocaleString()} rows
            </Alert.Title>
            <Alert.Description>
              {sync.data?.detail ??
                `${latency(sync.data?.latency_ms)} · version ${sync.data?.version_hash ?? "—"}`}
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <SectionCard
        actions={
          <InputGroup className="w-64">
            <InputGroup.Prefix>
              <Icon name="search" size={15} />
            </InputGroup.Prefix>
            <InputGroup.Input
              aria-label="Filter sources"
              onChange={(event) => setFilter(event.target.value)}
              placeholder="Filter by id, category or licence"
              value={filter}
            />
          </InputGroup>
        }
        description="Declarative catalogue, with the live operational state from the local database."
        title="Source registry"
      >
        <Table>
          <Table.ScrollContainer>
            <Table.Content aria-label="Source registry" className="min-w-[1100px]">
              <Table.Header>
                <Table.Column isRowHeader>Source</Table.Column>
                <Table.Column>Category</Table.Column>
                <Table.Column>Access</Table.Column>
                <Table.Column>Tier</Table.Column>
                <Table.Column>Credential</Table.Column>
                <Table.Column>Success</Table.Column>
                <Table.Column>p95</Table.Column>
                <Table.Column>Stale</Table.Column>
                <Table.Column>Licence</Table.Column>
                <Table.Column>Action</Table.Column>
              </Table.Header>
              <Table.Body>
                {sources.map((source) => {
                  const metrics = healthBySource[source.id];
                  const attempts = source.health?.attempts ?? 0;
                  const rate = source.health?.success_rate ?? metrics?.success_rate ?? 0;
                  const canSync =
                    source.access_method !== "manual_queue" &&
                    source.access_method !== "paid_reserved";
                  const credentialMissing =
                    source.credential.required && !source.credential.present;
                  return (
                    <Table.Row key={source.id}>
                      <Table.Cell>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs">{source.id}</span>
                          {source.access_method === "manual_queue" ? (
                            <Chip color="warning" size="sm" variant="soft">
                              manual
                            </Chip>
                          ) : null}
                          {source.access_method === "paid_reserved" ? (
                            <Chip color="default" size="sm" variant="soft">
                              reserved
                            </Chip>
                          ) : null}
                        </div>
                      </Table.Cell>
                      <Table.Cell className="text-xs">{source.category}</Table.Cell>
                      <Table.Cell className="font-mono text-[11px] text-muted">
                        {source.access_method}
                      </Table.Cell>
                      <Table.Cell className="text-xs">{source.ttl_class}</Table.Cell>
                      <Table.Cell>
                        {source.credential.required ? (
                          <Tooltip>
                            <Tooltip.Trigger>
                              <span className="inline-flex">
                                <Chip
                                  color={source.credential.present ? "success" : "danger"}
                                  size="sm"
                                  variant="soft"
                                >
                                  {source.credential.present ? "ready" : "missing"}
                                </Chip>
                              </span>
                            </Tooltip.Trigger>
                            <Tooltip.Content>
                              <div className="max-w-xs text-xs">
                                <p className="font-semibold">
                                  {source.credential.env ?? "credential"}
                                </p>
                                {source.credential.notes ? <p>{source.credential.notes}</p> : null}
                              </div>
                            </Tooltip.Content>
                          </Tooltip>
                        ) : source.credential.env ? (
                          <Chip size="sm" variant="soft">
                            optional
                          </Chip>
                        ) : (
                          <span className="text-xs text-muted">—</span>
                        )}
                      </Table.Cell>
                      <Table.Cell className="valor-mono text-xs">
                        {attempts > 0 ? percent(rate, 0) : "—"}
                      </Table.Cell>
                      <Table.Cell className="valor-mono text-xs">
                        {source.health?.p95_latency_ms
                          ? latency(source.health.p95_latency_ms)
                          : "—"}
                      </Table.Cell>
                      <Table.Cell className="text-xs">
                        {source.health?.staleness_days === null ||
                        source.health?.staleness_days === undefined
                          ? "—"
                          : `${source.health.staleness_days}d`}
                      </Table.Cell>
                      <Table.Cell className="max-w-64">
                        <span className="text-xs text-muted">{source.license}</span>
                        {!source.redistribute ? (
                          <Chip className="ml-2" color="danger" size="sm" variant="soft">
                            no export
                          </Chip>
                        ) : null}
                      </Table.Cell>
                      <Table.Cell>
                        {canSync ? (
                          <Button
                            isDisabled={credentialMissing}
                            isPending={sync.isPending && synced === source.id}
                            onPress={() => handleSync(source.id)}
                            size="sm"
                            variant="tertiary"
                          >
                            Sync
                          </Button>
                        ) : (
                          <span className="text-xs text-muted">—</span>
                        )}
                      </Table.Cell>
                    </Table.Row>
                  );
                })}
              </Table.Body>
            </Table.Content>
          </Table.ScrollContainer>
        </Table>

        <div className="mt-4 border-t border-border pt-4">
          <Typography className="valor-kpi-label" type="body-xs">
            Degradation policy
          </Typography>
          <p className="mt-1.5 text-sm text-muted">
            When an upstream source fails, the resolver serves the cached value flagged{" "}
            <span className="font-mono text-warning">STALE</span> rather than failing the
            request; if no cached value exists the input is queued for manual review with its
            reason. No un-provenanced number ever reaches an engine.
          </p>
          <div className="mt-3">
            <ProgressBar
              aria-label="Redistributable share of the registry"
              color="success"
              formatOptions={{ style: "percent" }}
              maxValue={Math.max(stats.total, 1)}
              value={stats.redistributable}
            />
            <p className="mt-1 text-xs text-muted">
              {stats.redistributable} of {stats.total} sources may appear in exports
              (NFR-7).
            </p>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        description="Every number VALOR shows comes from one of these rows."
        title="Reading the numbers"
      >
        <div className="grid gap-4 text-sm md:grid-cols-3">
          <div>
            <Typography className="font-medium" type="body-sm">
              Success rate
            </Typography>
            <p className="mt-1 text-xs text-muted">
              Share of recorded attempts that returned a value. A source that fails is
              skipped by the cascade, not fatal to the request.
            </p>
          </div>
          <div>
            <Typography className="font-medium" type="body-sm">
              p95 latency
            </Typography>
            <p className="mt-1 text-xs text-muted">
              The 95th percentile over the last 200 attempts, measured at the source
              boundary.
            </p>
          </div>
          <div>
            <Typography className="font-medium" type="body-sm">
              Staleness
            </Typography>
            <p className="mt-1 text-xs text-muted">
              Days since the last successful fetch. The tier TTL decides when a value is
              refreshed; past it, a value is served flagged{" "}
              <span className="font-mono">STALE</span>.
            </p>
          </div>
        </div>
        <Button
          className="mt-4"
          onPress={() => setSelectedMethod(null)}
          size="sm"
          variant="tertiary"
        >
          Back to the dashboard
        </Button>
      </SectionCard>
    </div>
  );
}
