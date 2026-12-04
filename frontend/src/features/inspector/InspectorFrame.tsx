import {
  Accordion,
  Alert,
  Card,
  CardContent,
  Chip,
  ListBox,
  Select,
  Typography,
} from "@heroui/react";
import { useMemo } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { ProvenanceChip } from "@/components/ui/ProvenanceChip";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { TornadoChart } from "@/features/dashboard/charts/TornadoChart";
import { useValuation } from "@/hooks/useValorData";
import { methodLabel, money, percent } from "@/lib/format";
import { Formula } from "@/lib/katex";
import { useUiStore } from "@/stores/uiStore";

const DEFAULT_COMPANY = "c_demo_0001";

/**
 * Method Inspector (PRD FR-4.2).
 *
 * The formula typeset with KaTeX, the numbers substituted into it, the
 * step-by-step derivation, and the provenance of every input — so a reviewer
 * can audit a single method without leaving the frame.
 */
export function InspectorFrame() {
  const navigate = useNavigate();
  const params = useParams<{ method?: string }>();
  const setSelectedMethod = useUiStore((state) => state.setSelectedMethod);
  const asOf = new Date().toISOString().slice(0, 10);
  const { data, isLoading } = useValuation(DEFAULT_COMPANY, asOf);

  const briefs = data?.briefs ?? [];
  const method = params.method ?? briefs[0]?.method ?? null;
  const brief = useMemo(
    () => briefs.find((item) => item.method === method) ?? null,
    [briefs, method],
  );
  const detail = method ? data?.details?.[method] : undefined;

  if (isLoading) return <LoadingPanel label="Loading method detail…" />;
  if (!brief) {
    return (
      <EmptyState
        description="Run a valuation first — the inspector renders the engine's own derivation."
        icon="inspector"
        title="Nothing to inspect"
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        {/* ---------------------------------------------------- method picker */}
        <Card variant="tertiary">
          <CardContent className="px-3 py-3">
            <Typography className="valor-kpi-label mb-2" type="body-xs">
              Methods
            </Typography>
            <Select
              aria-label="Method"
              onChange={(value) => {
                const next = String(value ?? "");
                setSelectedMethod(next);
                navigate(`/inspector/${next}`);
              }}
              selectedKey={method ?? undefined}
              variant="secondary"
            >
              <Select.Trigger>
                <Select.Value />
                <Select.Indicator />
              </Select.Trigger>
              <Select.Popover>
                <ListBox>
                  {briefs.map((item) => (
                    <ListBox.Item id={item.method} key={item.method} textValue={item.method}>
                      {methodLabel(item.method)}
                    </ListBox.Item>
                  ))}
                </ListBox>
              </Select.Popover>
            </Select>

            <div className="mt-4 space-y-2">
              <Chip
                color={brief.applicable ? "success" : "warning"}
                size="sm"
                variant="soft"
              >
                {brief.applicable ? "applied" : "excluded"}
              </Chip>
              <p className="text-xs text-muted">
                Family <span className="font-medium text-foreground">{brief.family}</span> ·
                basis <span className="font-medium text-foreground">{brief.value_basis}</span>
              </p>
              {brief.exclusion_reason ? (
                <Alert status="warning">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Excluded</Alert.Title>
                    <Alert.Description>{brief.exclusion_reason}</Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : null}
            </div>
          </CardContent>
        </Card>

        {/* ------------------------------------------------------- derivation */}
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Point estimate" value={money(brief.point)} />
            <StatTile label="P10" value={money(brief.quantiles.p10)} />
            <StatTile label="P90" value={money(brief.quantiles.p90)} />
            <StatTile
              label="Data quality"
              tone={brief.data_quality >= 0.6 ? "success" : "warning"}
              value={percent(brief.data_quality, 0)}
            />
          </div>

          <SectionCard
            description="Every step of the calculation with the actual numbers substituted in."
            title="Derivation"
          >
            {detail && detail.derivation.length > 0 ? (
              <ol className="space-y-4">
                {detail.derivation.map((step, index) => (
                  <li className="border-l-2 border-border pl-4" key={`${step.label}-${index}`}>
                    <Typography className="font-medium" type="body-sm">
                      {step.label}
                    </Typography>
                    <div className="mt-1.5 rounded-md bg-default px-3 py-2">
                      <Formula tex={step.formula} />
                    </div>
                    <p className="mt-1.5 font-mono text-xs text-muted">{step.substituted}</p>
                    {step.result !== null && step.result !== undefined ? (
                      <p className="mt-1 text-sm font-medium">
                        = {money(step.result)}
                        {step.note ? (
                          <span className="ml-2 text-xs font-normal text-muted">{step.note}</span>
                        ) : null}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-muted">
                This method does not publish a step-by-step derivation.
              </p>
            )}
          </SectionCard>

          {detail && detail.sensitivities.length > 0 ? (
            <SectionCard
              description="∂V/∂x for the top-5 drivers — the tornado behind the headline."
              title="Driver sensitivity"
            >
              <TornadoChart method={brief.method} sensitivities={detail.sensitivities} />
            </SectionCard>
          ) : null}
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="Every value in this method and where it came from."
          title="Input provenance"
        >
          <ul className="space-y-2">
            {(brief.provenance_detail ?? []).length === 0 ? (
              <li className="text-sm text-muted">No provenance records attached.</li>
            ) : (
              brief.provenance_detail.map((provenance) => (
                <li
                  className="flex items-start justify-between gap-3 border-b border-border pb-2 last:border-0"
                  key={`${provenance.source_id}-${provenance.version_hash}`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <ProvenanceChip provenance={provenance} />
                      <span className="font-mono text-[11px] text-muted">
                        {provenance.version_hash}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-muted">
                      as of {provenance.as_of_date} · retrieved{" "}
                      {new Date(provenance.retrieval_ts).toLocaleString()} ·{" "}
                      {provenance.confidence} · {provenance.ttl_class} tier
                    </p>
                    <p className="text-xs text-muted">{provenance.license}</p>
                  </div>
                  {provenance.url ? (
                    <a
                      className="shrink-0 text-xs text-accent underline"
                      href={provenance.url}
                      rel="noreferrer"
                      target="_blank"
                    >
                      source
                    </a>
                  ) : null}
                </li>
              ))
            )}
          </ul>
        </SectionCard>

        <SectionCard
          description="Terminal-value and diagnostics checks that feed the reliability score."
          title="Diagnostics"
        >
          <Accordion>
            <Accordion.Item id="diagnostics">
              <Accordion.Heading>
                <Accordion.Trigger>
                  Engine diagnostics
                  <Accordion.Indicator />
                </Accordion.Trigger>
              </Accordion.Heading>
              <Accordion.Panel>
                <Accordion.Body>
                  <dl className="space-y-1.5 text-sm">
                    {Object.entries(brief.diagnostics ?? {}).map(([key, value]) => (
                      <div className="flex justify-between gap-3" key={key}>
                        <dt className="text-muted">{key.replace(/_/g, " ")}</dt>
                        <dd className="font-mono text-xs">
                          {typeof value === "number"
                            ? value.toLocaleString()
                            : JSON.stringify(value)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </Accordion.Body>
              </Accordion.Panel>
            </Accordion.Item>
            <Accordion.Item id="assumptions">
              <Accordion.Heading>
                <Accordion.Trigger>
                  Assumptions used
                  <Accordion.Indicator />
                </Accordion.Trigger>
              </Accordion.Heading>
              <Accordion.Panel>
                <Accordion.Body>
                  <dl className="space-y-1.5 text-sm">
                    {Object.entries(brief.assumptions ?? {}).map(([key, value]) => (
                      <div className="flex justify-between gap-3" key={key}>
                        <dt className="text-muted">{key.replace(/_/g, " ")}</dt>
                        <dd className="font-mono text-xs">{String(value)}</dd>
                      </div>
                    ))}
                  </dl>
                </Accordion.Body>
              </Accordion.Panel>
            </Accordion.Item>
            {detail?.warnings.length ? (
              <Accordion.Item id="warnings">
                <Accordion.Heading>
                  <Accordion.Trigger>
                    Warnings ({detail.warnings.length})
                    <Accordion.Indicator />
                  </Accordion.Trigger>
                </Accordion.Heading>
                <Accordion.Panel>
                  <Accordion.Body>
                    <ul className="space-y-1 text-sm text-warning">
                      {detail.warnings.map((warning) => (
                        <li key={warning}>{warning}</li>
                      ))}
                    </ul>
                  </Accordion.Body>
                </Accordion.Panel>
              </Accordion.Item>
            ) : null}
          </Accordion>
        </SectionCard>
      </div>
    </div>
  );
}
