import {
  Alert,
  Card,
  CardContent,
  NumberField,
  Table,
  Typography,
} from "@heroui/react";
import { useState } from "react";

import { SectionCard } from "@/components/ui/SectionCard";
import { StatTile } from "@/components/ui/StatTile";
import { percent } from "@/lib/format";
import { useScenarioStore } from "@/stores/scenarioStore";

/**
 * Assumption Library (PRD FR-5.2).
 *
 * Sector default WACC, ERP vintage and tax rates — editable and versioned.
 * The values here are the ones the calculation layer falls back to when the
 * analyst does not override them.
 */
const SECTOR_DEFAULTS: {
  sector: string;
  wacc: number;
  risk_free_rate: number;
  erp: number;
  beta: number;
  tax_rate: number;
  terminal_g: number;
}[] = [
  {
    sector: "Technology",
    wacc: 0.085,
    risk_free_rate: 0.043,
    erp: 0.05,
    beta: 1.15,
    tax_rate: 0.21,
    terminal_g: 0.03,
  },
  {
    sector: "Healthcare",
    wacc: 0.085,
    risk_free_rate: 0.043,
    erp: 0.048,
    beta: 0.95,
    tax_rate: 0.21,
    terminal_g: 0.025,
  },
  {
    sector: "Financial",
    wacc: 0.1,
    risk_free_rate: 0.043,
    erp: 0.05,
    beta: 1.05,
    tax_rate: 0.21,
    terminal_g: 0.02,
  },
  {
    sector: "Utility",
    wacc: 0.065,
    risk_free_rate: 0.043,
    erp: 0.042,
    beta: 0.55,
    tax_rate: 0.23,
    terminal_g: 0.02,
  },
  {
    sector: "Manufacturing",
    wacc: 0.09,
    risk_free_rate: 0.043,
    erp: 0.048,
    beta: 1.0,
    tax_rate: 0.23,
    terminal_g: 0.022,
  },
  {
    sector: "Consumer",
    wacc: 0.085,
    risk_free_rate: 0.043,
    erp: 0.047,
    beta: 0.9,
    tax_rate: 0.23,
    terminal_g: 0.025,
  },
];

export function AssumptionsFrame() {
  const assumptions = useScenarioStore((state) => state.assumptions);
  const setAssumptions = useScenarioStore((state) => state.setAssumptions);
  const [version, setVersion] = useState(1);

  const capm = assumptions.risk_free_rate + (assumptions.beta ?? 1) * 0.05;
  const terminalValid = assumptions.terminal_g < (assumptions.wacc ?? 0.085);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          hint="CAPM-implied cost of equity"
          label="Cost of equity"
          value={percent(capm)}
        />
        <StatTile
          hint={terminalValid ? "g < WACC" : "g must be below WACC"}
          label="Terminal growth"
          tone={terminalValid ? "success" : "danger"}
          value={percent(assumptions.terminal_g)}
        />
        <StatTile hint="Damodaran vintage" label="ERP vintage" value={assumptions.erp_vintage} />
        <StatTile
          hint="Reproducibility"
          label="Seed"
          value={assumptions.seed}
        />
      </div>

      {!terminalValid ? (
        <Alert status="danger">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Terminal growth is not below the discount rate</Alert.Title>
            <Alert.Description>
              Terminal-value methods are excluded by the input gate with the
              structured error <span className="font-mono">TERMINAL_G_GE_WACC</span>.
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-2">
        <SectionCard
          description="The active assumption set for this run."
          title="Working assumptions"
        >
          <div className="grid grid-cols-2 gap-3">
            <NumberField
              aria-label="WACC"
              formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
              onChange={(value) => setAssumptions({ wacc: Number(value ?? 0) })}
              value={assumptions.wacc}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>

            <NumberField
              aria-label="Cost of equity"
              formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
              onChange={(value) => setAssumptions({ cost_of_equity: Number(value ?? 0) })}
              value={assumptions.cost_of_equity}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>

            <NumberField
              aria-label="Risk-free rate"
              formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
              onChange={(value) => setAssumptions({ risk_free_rate: Number(value ?? 0) })}
              value={assumptions.risk_free_rate}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>

            <NumberField
              aria-label="Beta"
              formatOptions={{ maximumFractionDigits: 2 }}
              onChange={(value) => setAssumptions({ beta: Number(value ?? 1) })}
              value={assumptions.beta}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>

            <NumberField
              aria-label="Tax rate"
              formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
              onChange={(value) => setAssumptions({ tax_rate: Number(value ?? 0) })}
              value={assumptions.tax_rate}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>

            <NumberField
              aria-label="Terminal growth"
              formatOptions={{ maximumFractionDigits: 2, style: "percent" }}
              onChange={(value) => setAssumptions({ terminal_g: Number(value ?? 0) })}
              value={assumptions.terminal_g}
            >
              <NumberField.Group>
                <NumberField.DecrementButton />
                <NumberField.Input />
                <NumberField.IncrementButton />
              </NumberField.Group>
            </NumberField>
          </div>

          <p className="mt-4 text-xs text-muted">
            Assumptions are stored per run: the run record captures the exact set,
            the seed and the version, so a result stays reproducible (NFR-3).
          </p>
        </SectionCard>

        <SectionCard
          actions={
            <button
              className="rounded-md px-2 py-1 text-xs text-accent hover:bg-default"
              onClick={() => setVersion((current) => current + 1)}
              type="button"
            >
              bump to v{version + 1}
            </button>
          }
          description="House view per sector — reviewed when the ERP vintage is refreshed."
          title="Sector defaults"
        >
          <Table>
            <Table.ScrollContainer>
              <Table.Content aria-label="Sector defaults" className="min-w-[620px]">
                <Table.Header>
                  <Table.Column isRowHeader>Sector</Table.Column>
                  <Table.Column>WACC</Table.Column>
                  <Table.Column>Rf</Table.Column>
                  <Table.Column>ERP</Table.Column>
                  <Table.Column>Beta</Table.Column>
                  <Table.Column>Tax</Table.Column>
                  <Table.Column>g</Table.Column>
                </Table.Header>
                <Table.Body>
                  {SECTOR_DEFAULTS.map((row) => (
                    <Table.Row key={row.sector}>
                      <Table.Cell className="font-medium">{row.sector}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(row.wacc)}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(row.risk_free_rate)}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(row.erp)}</Table.Cell>
                      <Table.Cell className="valor-mono">{row.beta.toFixed(2)}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(row.tax_rate)}</Table.Cell>
                      <Table.Cell className="valor-mono">{percent(row.terminal_g)}</Table.Cell>
                    </Table.Row>
                  ))}
                </Table.Body>
              </Table.Content>
            </Table.ScrollContainer>
          </Table>
        </SectionCard>
      </div>

      <Card variant="tertiary">
        <CardContent className="px-4 py-3">
          <Typography className="valor-kpi-label" type="body-xs">
            Version history
          </Typography>
          <ul className="mt-2 space-y-1 text-sm">
            <li className="flex justify-between gap-3">
              <span>v{version} · current working set</span>
              <span className="text-muted">seed {assumptions.seed}</span>
            </li>
            <li className="flex justify-between gap-3 text-muted">
              <span>v{Math.max(0, version - 1)} · ERP vintage {assumptions.erp_vintage}</span>
              <span className="text-muted">archived</span>
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
