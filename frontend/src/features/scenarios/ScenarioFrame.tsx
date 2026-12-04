import {
  Alert,
  Button,
  Card,
  CardContent,
  Chip,
  NumberField,
  ProgressBar,
  Slider,
  Typography,
} from "@heroui/react";
import { useMemo } from "react";

import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { money, percent } from "@/lib/format";
import {
  scenarioProbability,
  useScenarioStore,
  type Scenario,
} from "@/stores/scenarioStore";

/**
 * Scenario Studio (PRD FR-4.3).
 *
 * Bull / base / bear with probability weights, feeding the First Chicago engine
 * and the Monte Carlo simulation. The probability weights must sum to 1.0 —
 * the First Chicago engine fails fast otherwise, and the UI says so before the
 * run does.
 */
export function ScenarioFrame() {
  const scenarios = useScenarioStore((state) => state.scenarios);
  const updateScenario = useScenarioStore((state) => state.updateScenario);
  const resetScenarios = useScenarioStore((state) => state.resetScenarios);
  const simulation = useScenarioStore((state) => state.simulation);
  const setSimulation = useScenarioStore((state) => state.setSimulation);

  const probability = useMemo(() => scenarioProbability(scenarios), [scenarios]);
  const balanced = Math.abs(probability - 1) < 0.001;

  const expected = useMemo(
    () =>
      scenarios.reduce(
        (total, scenario) => total + scenario.probability * scenario.value,
        0,
      ),
    [scenarios],
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          hint={balanced ? "Weights sum to 1.0" : "Weights must sum to 1.0"}
          label="Probability total"
          tone={balanced ? "success" : "warning"}
          value={percent(probability, 1)}
        />
        <StatTile
          hint="Probability-weighted value"
          label="First Chicago EV"
          value={money(expected)}
        />
        <StatTile
          hint={simulation.enabled ? "Seeded and reproducible" : "Disabled"}
          label="Monte Carlo paths"
          value={simulation.paths.toLocaleString()}
        />
        <StatTile
          hint="Same seed ⇒ same paths"
          label="Simulation seed"
          value={simulation.seed}
        />
      </div>

      {!balanced ? (
        <Alert status="warning">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Probabilities must sum to 1.0</Alert.Title>
            <Alert.Description>
              The First Chicago engine fails fast on unbalanced weights
              (structured error <span className="font-mono">INVALID_ASSUMPTION</span>).
              Adjust the weights to {percent(probability - (probability - 1), 1)} sum.
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-3">
        {scenarios.map((scenario) => (
          <ScenarioCard
            key={scenario.id}
            onChange={(patch) => updateScenario(scenario.id, patch)}
            scenario={scenario}
          />
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          actions={
            <Button onPress={resetScenarios} size="sm" variant="tertiary">
              Reset
            </Button>
          }
          description="Monte Carlo settings — seeded, so the same run reproduces the same paths."
          title="Simulation"
        >
          <div className="space-y-4">
            <div>
              <Typography className="text-sm" type="body-sm">
                Paths: {simulation.paths.toLocaleString()}
              </Typography>
              <Slider
                aria-label="Monte Carlo paths"
                maxValue={50_000}
                minValue={1_000}
                onChange={(value) =>
                  setSimulation({ paths: Number(Array.isArray(value) ? value[0] : value) })
                }
                step={1_000}
                value={simulation.paths}
              />
            </div>
            <div>
              <Typography className="text-sm" type="body-sm">
                Seed: {simulation.seed}
              </Typography>
              <Slider
                aria-label="Simulation seed"
                maxValue={9_999}
                minValue={1}
                onChange={(value) =>
                  setSimulation({ seed: Number(Array.isArray(value) ? value[0] : value) })
                }
                step={1}
                value={simulation.seed}
              />
            </div>
            <p className="text-xs text-muted">
              NFR-1 budget: 10 000 paths complete in under 8 s on the calculation
              layer.
            </p>
          </div>
        </SectionCard>

        <SectionCard
          description="How the scenario values are turned into the probability-weighted result."
          title="Method"
        >
          <div className="space-y-3 text-sm">
            <FormulaBlock tex="V = \\sum_i p_i \\cdot V_i" />
            <ul className="space-y-1.5">
              {scenarios.map((scenario) => (
                <li className="flex justify-between gap-3" key={scenario.id}>
                  <span className="text-muted">
                    {scenario.name} ({percent(scenario.probability, 0)})
                  </span>
                  <span className="font-mono text-xs">
                    {money(scenario.probability * scenario.value)}
                  </span>
                </li>
              ))}
            </ul>
            <div className="flex justify-between border-t border-border pt-2 font-medium">
              <span>First Chicago enterprise value</span>
              <span>{money(expected)}</span>
            </div>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}

function ScenarioCard({
  scenario,
  onChange,
}: {
  scenario: Scenario;
  onChange: (patch: Partial<Scenario>) => void;
}) {
  return (
    <Card variant="tertiary">
      <CardContent className="space-y-3 px-4 py-4">
        <div className="flex items-center justify-between">
          <Typography className="font-semibold" type="h4">
            {scenario.name}
          </Typography>
          <Chip
            color={scenario.id === "bear" ? "danger" : scenario.id === "bull" ? "success" : "accent"}
            size="sm"
            variant="soft"
          >
            {percent(scenario.probability, 0)}
          </Chip>
        </div>

        <div>
          <Typography className="mb-1 text-xs text-muted" type="body-xs">
            Probability
          </Typography>
          <ProgressBar
            aria-label={`${scenario.name} probability`}
            color="accent"
            formatOptions={{ style: "percent" }}
            maxValue={1}
            value={scenario.probability}
          />
        </div>

        <NumberField
          aria-label={`${scenario.name} enterprise value`}
          formatOptions={{ maximumFractionDigits: 0, style: "currency", currency: "USD" }}
          onChange={(value) => onChange({ value: Number(value ?? 0) })}
          value={scenario.value}
        >
          <NumberField.Group>
            <NumberField.DecrementButton />
            <NumberField.Input />
            <NumberField.IncrementButton />
          </NumberField.Group>
        </NumberField>

        <div className="grid grid-cols-2 gap-2">
          <NumberField
            aria-label={`${scenario.name} terminal growth`}
            formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
            onChange={(value) =>
              onChange({
                overrides: { ...scenario.overrides, terminal_g: Number(value ?? 0) },
              })
            }
            value={scenario.overrides.terminal_g ?? 0.03}
          >
            <NumberField.Group>
              <NumberField.DecrementButton />
              <NumberField.Input />
              <NumberField.IncrementButton />
            </NumberField.Group>
          </NumberField>

          <NumberField
            aria-label={`${scenario.name} revenue growth`}
            formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
            onChange={(value) =>
              onChange({
                overrides: { ...scenario.overrides, revenue_growth: Number(value ?? 0) },
              })
            }
            value={scenario.overrides.revenue_growth ?? 0.08}
          >
            <NumberField.Group>
              <NumberField.DecrementButton />
              <NumberField.Input />
              <NumberField.IncrementButton />
            </NumberField.Group>
          </NumberField>
        </div>
      </CardContent>
    </Card>
  );
}

function FormulaBlock({ tex }: { tex: string }) {
  return (
    <div className="rounded-md bg-default px-3 py-2 font-mono text-sm">{tex}</div>
  );
}
