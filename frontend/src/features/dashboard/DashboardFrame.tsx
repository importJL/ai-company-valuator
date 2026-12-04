import { Alert, Card, CardContent, Chip, Typography } from "@heroui/react";
import { useMemo } from "react";
import { useNavigate } from "react-router-dom";

import { DataReadinessPanel } from "@/components/ui/DataReadinessPanel";
import { Icon } from "@/components/ui/Icon";
import { MethodTable } from "@/components/ui/MethodTable";
import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { DistributionHistogram } from "@/features/dashboard/charts/DistributionHistogram";
import { FootballFieldChart } from "@/features/dashboard/charts/FootballFieldChart";
import { PeerScatterChart } from "@/features/dashboard/charts/PeerScatterChart";
import { TornadoChart } from "@/features/dashboard/charts/TornadoChart";
import { useValuation } from "@/hooks/useValorData";
import { confidenceBand, money, number, percent } from "@/lib/format";
import { useUiStore } from "@/stores/uiStore";
import { useValuationStore } from "@/stores/valuationStore";

const DEFAULT_COMPANY = "c_demo_0001";

/**
 * Valuation Dashboard (PRD FR-4.1).
 *
 * Football field · distribution histogram · tornado sensitivity · peer scatter
 * — plus the reconciled headline, the confidence band and the plain-language
 * narrative. This is the frame the PRD's B12 principles are visible in:
 * a distribution rather than a point, and every exclusion visible.
 */
export function DashboardFrame() {
  const navigate = useNavigate();
  const selectedMethod = useUiStore((state) => state.selectedMethod);
  const setSelectedMethod = useUiStore((state) => state.setSelectedMethod);
  const ticker = useValuationStore((state) => state.ticker);
  const run = useValuationStore((state) => state.response);
  const asOf = new Date().toISOString().slice(0, 10);
  const { data: demoData, isLoading: demoLoading, isError, error } = useValuation(
    DEFAULT_COMPANY,
    asOf,
  );

  // The live run (from the toolbar) wins; the demo fixture is the fallback so
  // the frame is never empty.
  const data = run ?? demoData;
  const isLoading = !run && demoLoading;
  const ensemble = data?.ensemble ?? null;
  const briefs = data?.briefs ?? [];

  const selectedBrief = useMemo(
    () => briefs.find((brief) => brief.method === selectedMethod) ?? briefs[0],
    [briefs, selectedMethod],
  );
  const selectedDetail = selectedBrief ? data?.details?.[selectedBrief.method] : undefined;

  if (isLoading) return <LoadingPanel label="Hydrating the source cascade…" />;
  if (isError) {
    return (
      <EmptyState
        description={
          error instanceof Error ? error.message : "The valuation service is unreachable."
        }
        icon="warning"
        title="Could not run the valuation"
      />
    );
  }
  if (!data || !ensemble) {
    return (
      <EmptyState
        description="Trigger a valuation run from the toolbar to populate this frame."
        icon="dashboard"
        title="No valuation yet"
      />
    );
  }

  const currency = ensemble.currency;
  const perShare = ensemble.per_share ?? {};

  return (
    <div className="space-y-4">
      {/* ---------------------------------------------------------- headline */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatTile
          hint={
            data.run.company_name
              ? `${data.run.company_name} · ${money(ensemble.p10, currency)} – ${money(ensemble.p90, currency)}`
              : `${money(ensemble.p10, currency)} – ${money(ensemble.p90, currency)}`
          }
          icon="dashboard"
          label="P50 equity value"
          value={money(ensemble.p50, currency)}
        />
        <StatTile
          hint={`${percent(ensemble.disagreement)} weighted log dispersion`}
          icon="scenarios"
          label="Disagreement"
          tone={ensemble.disagreement > 0.5 ? "warning" : "default"}
          value={percent(ensemble.disagreement)}
        />
        <StatTile
          hint={ensemble.confidence_band}
          icon="check"
          label="Confidence"
          tone={confidenceBand(ensemble.confidence)}
          value={number(ensemble.confidence, 2)}
        />
        <StatTile
          hint={`engine: ${ensemble.algorithm}`}
          icon="sources"
          label="Effective methods"
          value={number(ensemble.effective_methods, 1)}
        />
        <StatTile
          hint={perShare.p50 ? `P10 ${money(perShare.p10, currency)} · P90 ${money(perShare.p90, currency)}` : undefined}
          icon="info"
          label="Per share (P50)"
          value={perShare.p50 ? money(perShare.p50, currency) : "—"}
        />
      </div>

      {/* ----------------------------------------------- data readiness */}
      {data?.acquisition ? (
        <DataReadinessPanel acquisition={data.acquisition} ticker={ticker} />
      ) : null}

      {/* --------------------------------------------------------- narrative */}
      <Alert status={ensemble.confidence >= 0.55 ? "default" : "warning"}>
        <Alert.Indicator />
        <Alert.Content>
          <Alert.Title>Reconciliation</Alert.Title>
          <Alert.Description>{ensemble.narrative}</Alert.Description>
        </Alert.Content>
      </Alert>

      {/* -------------------------------------------------- football field */}
      <SectionCard
        description="Every applicable method, normalised to equity value, with the consensus band behind it."
        title="Football field"
      >
        <FootballFieldChart
          consolidated={data.football_field?.consolidated}
          currency={currency}
          entries={data.football_field?.entries ?? []}
          onSelect={(method) => {
            setSelectedMethod(method);
            navigate(`/inspector/${method}`);
          }}
          selected={selectedMethod}
        />
      </SectionCard>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="Posterior predictive of the reconciled distribution — disagreement widens the tails."
          title="Distribution"
        >
          <DistributionHistogram
            briefs={briefs}
            currency={currency}
            p10={ensemble.p10}
            p50={ensemble.p50}
            p90={ensemble.p90}
            weights={ensemble.method_weights}
          />
        </SectionCard>

        <SectionCard
          description={
            selectedBrief
              ? `Driver elasticities for ${selectedBrief.method.replace(/_/g, " ")}`
              : "Driver elasticities"
          }
          title="Sensitivity"
        >
          {selectedDetail && selectedDetail.sensitivities.length > 0 ? (
            <TornadoChart
              method={selectedBrief?.method ?? ""}
              sensitivities={selectedDetail.sensitivities}
            />
          ) : (
            <p className="py-8 text-center text-sm text-muted">
              Select a method in the table below to see its driver sensitivity.
            </p>
          )}
        </SectionCard>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="The subject against its peer set, on the multiple used by the comparables engine."
          title="Peer scatter"
        >
          <PeerScatterChart
            currency={currency}
            metric="ev_ebitda"
            peers={data.peers ?? []}
            subjectMultiple={
              selectedBrief?.diagnostics?.peer_median_multiple as number | undefined
            }
          />
        </SectionCard>

        <SectionCard
          description="Weights, quality and the reasons behind every exclusion."
          title="Method contributions"
        >
          <MethodTable
            briefs={briefs}
            onSelect={(method) => {
              setSelectedMethod(method);
              navigate(`/inspector/${method}`);
            }}
            selected={selectedMethod}
            weights={ensemble.method_weights}
          />
        </SectionCard>
      </div>

      {/* ------------------------------------------------------- diagnostics */}
      <div className="grid gap-4 xl:grid-cols-3">
        <Card variant="tertiary">
          <CardContent className="px-4 py-3">
            <Typography className="valor-kpi-label" type="body-xs">
              Consensus statistics
            </Typography>
            <dl className="mt-2 space-y-1.5 text-sm">
              <Row label="Weighted mean" value={money(ensemble.weighted_mean, currency)} />
              <Row label="Weighted median" value={money(ensemble.weighted_median, currency)} />
              <Row label="Geometric mean" value={money(ensemble.geometric_mean, currency)} />
              <Row
                label="Harmonic mean"
                value={
                  ensemble.harmonic_mean === null || ensemble.harmonic_mean === undefined
                    ? "— (not multiple-based)"
                    : money(ensemble.harmonic_mean, currency)
                }
              />
            </dl>
          </CardContent>
        </Card>

        <Card variant="tertiary">
          <CardContent className="px-4 py-3">
            <Typography className="valor-kpi-label" type="body-xs">
              Run provenance
            </Typography>
            <dl className="mt-2 space-y-1.5 text-sm">
              <Row label="Run" value={data.run.id} mono />
              <Row label="Dataset version" value={data.run.dataset_version} mono />
              <Row label="Engine version" value={data.run.engine_version} mono />
              <Row label="Seed" value={String(data.run.seed)} mono />
              <Row label="Inputs hash" value={data.run.inputs_hash} mono />
            </dl>
          </CardContent>
        </Card>

        <Card variant="tertiary">
          <CardContent className="px-4 py-3">
            <Typography className="valor-kpi-label" type="body-xs">
              Excluded methods
            </Typography>
            {ensemble.excluded.length === 0 ? (
              <p className="mt-2 text-sm text-muted">
                Every requested method passed its gate.
              </p>
            ) : (
              <ul className="mt-2 space-y-2">
                {ensemble.excluded.map((item) => (
                  <li className="text-sm" key={item.method}>
                    <Chip color="warning" size="sm" variant="soft">
                      {item.method}
                    </Chip>
                    <p className="mt-0.5 text-xs text-muted">{item.reason}</p>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 flex items-center gap-1 text-xs text-muted">
              <Icon name="info" size={13} />
              Excluded methods stay visible — nothing is dropped silently.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Row({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className={`font-medium ${mono ? "font-mono text-xs" : ""}`}>{value}</dd>
    </div>
  );
}
