import {
  Alert,
  Button,
  Chip,
  ProgressBar,
  Table,
  Typography,
} from "@heroui/react";

import { EmptyState, LoadingPanel } from "@/components/ui/EmptyState";
import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { useBacktest } from "@/hooks/useValorData";
import { percent } from "@/lib/format";

/**
 * Backtest Console (PRD FR-5.3, B9).
 *
 * The ensemble is only accepted if it beats the best single method by ≥15 % on
 * MAPE *and* its 80 % interval covers 75–85 % of realised outcomes (AC-3).
 * When it does not, the engine falls back to the transparent linear pool
 * (B12 principle 5).
 */
export function BacktestFrame() {
  const { data, isLoading, isError, refetch, isFetching } = useBacktest();

  if (isLoading) return <LoadingPanel label="Running the historical validation…" />;
  if (isError || !data) {
    return (
      <EmptyState
        description="The backtest endpoint is unreachable."
        icon="warning"
        title="Backtest unavailable"
      />
    );
  }

  const coverageOk = data.coverage_80 >= 0.75 && data.coverage_80 <= 0.85;
  const skillOk = data.skill_vs_best_single >= 0.15;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          hint={`${data.n_deals} historical deals`}
          label="Ensemble MAPE"
          tone={skillOk ? "success" : "warning"}
          value={percent(data.mape)}
        />
        <StatTile
          hint="1 − MAPE_ensemble / MAPE_best_single"
          label="Skill vs best single"
          tone={skillOk ? "success" : "danger"}
          value={percent(data.skill_vs_best_single)}
        />
        <StatTile
          hint="Target band 75–85 %"
          label="80 % interval coverage"
          tone={coverageOk ? "success" : "warning"}
          value={percent(data.coverage_80)}
        />
        <StatTile
          hint="Mean log(P90/P10) — lower is tighter"
          label="Sharpness"
          value={data.sharpness.toFixed(3)}
        />
      </div>

      <Alert status={data.passed ? "success" : "warning"}>
        <Alert.Indicator />
        <Alert.Content>
          <Alert.Title>{data.passed ? "Ensemble accepted" : "Ensemble not accepted"}</Alert.Title>
          <Alert.Description>
            {data.notes.length
              ? data.notes.join(" ")
              : "Coverage and skill both inside the acceptance thresholds."}
          </Alert.Description>
        </Alert.Content>
      </Alert>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="Every single-method baseline against the ensemble."
          title="Method comparison"
        >
          <Table>
            <Table.ScrollContainer>
              <Table.Content aria-label="Method MAPE" className="min-w-[420px]">
                <Table.Header>
                  <Table.Column isRowHeader>Method</Table.Column>
                  <Table.Column>MAPE</Table.Column>
                  <Table.Column>Relative</Table.Column>
                </Table.Header>
                <Table.Body>
                  {Object.entries(data.per_method_mape).map(([method, mape]) => (
                    <Table.Row key={method}>
                      <Table.Cell className="font-medium">{method}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(mape)}</Table.Cell>
                      <Table.Cell>
                        <div className="flex items-center gap-2">
                          <ProgressBar
                            aria-label={`${method} error`}
                            color="danger"
                            maxValue={Math.max(...Object.values(data.per_method_mape), 0.01)}
                            value={mape}
                          />
                        </div>
                      </Table.Cell>
                    </Table.Row>
                  ))}
                  <Table.Row>
                    <Table.Cell className="font-medium text-accent">Ensemble</Table.Cell>
                    <Table.Cell className="valor-mono font-medium text-accent">
                      {percent(data.mape)}
                    </Table.Cell>
                    <Table.Cell>
                      <ProgressBar
                        aria-label="Ensemble error"
                        color="accent"
                        maxValue={Math.max(...Object.values(data.per_method_mape), 0.01)}
                        value={data.mape}
                      />
                    </Table.Cell>
                  </Table.Row>
                </Table.Body>
              </Table.Content>
            </Table.ScrollContainer>
          </Table>
        </SectionCard>

        <SectionCard
          description="Interval quality — coverage against sharpness."
          title="Interval calibration"
        >
          <div className="space-y-4">
            <div>
              <div className="flex items-baseline justify-between text-sm">
                <span className="text-muted">Empirical coverage (P10–P90)</span>
                <span className="font-medium">{percent(data.coverage_80)}</span>
              </div>
              <ProgressBar
                aria-label="Empirical coverage"
                color={coverageOk ? "success" : "warning"}
                maxValue={1}
                value={data.coverage_80}
              />
              <p className="mt-1 text-xs text-muted">
                Acceptance band 75–85 %. Outside it, the intervals are recalibrated
                with isotonic regression on ``coverage_80`` (B9).
              </p>
            </div>

            <div>
              <div className="flex items-baseline justify-between text-sm">
                <span className="text-muted">Pinball loss (P10 / P90)</span>
                <span className="font-medium">
                  {data.pinball_10.toFixed(3)} / {data.pinball_90.toFixed(3)}
                </span>
              </div>
            </div>

            <div>
              <div className="flex items-baseline justify-between text-sm">
                <span className="text-muted">Sharpness</span>
                <span className="font-medium">{data.sharpness.toFixed(3)}</span>
              </div>
              <Typography className="mt-1 text-xs text-muted" type="body-xs">
                Lower is better, subject to the coverage constraint — a tight
                interval that misses outcomes is not an interval, it is a guess.
              </Typography>
            </div>

            <div className="flex items-center justify-between border-t border-border pt-3">
              <Chip color={data.passed ? "success" : "warning"} variant="soft">
                {data.passed ? "gate passed" : "gate failed"}
              </Chip>
              <Button
                isPending={isFetching}
                onPress={() => void refetch()}
                size="sm"
                variant="secondary"
              >
                Re-run backtest
              </Button>
            </div>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
