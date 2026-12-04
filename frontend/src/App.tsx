import { Suspense, lazy } from "react";
import { Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/AppShell";
import { TopBar } from "@/components/layout/TopBar";
import { LoadingPanel } from "@/components/ui/EmptyState";

// The frames are code-split: ECharts and KaTeX are only loaded by the frames
// that need them, which keeps the initial bundle small.
const DashboardFrame = lazy(() =>
  import("@/features/dashboard/DashboardFrame").then((m) => ({ default: m.DashboardFrame })),
);
const InspectorFrame = lazy(() =>
  import("@/features/inspector/InspectorFrame").then((m) => ({ default: m.InspectorFrame })),
);
const ScenarioFrame = lazy(() =>
  import("@/features/scenarios/ScenarioFrame").then((m) => ({ default: m.ScenarioFrame })),
);
const AuditFrame = lazy(() =>
  import("@/features/audit/AuditFrame").then((m) => ({ default: m.AuditFrame })),
);
const DataFrame = lazy(() =>
  import("@/features/data/DataFrame").then((m) => ({ default: m.DataFrame })),
);
const SourcesFrame = lazy(() =>
  import("@/features/sources/SourcesFrame").then((m) => ({ default: m.SourcesFrame })),
);
const AssumptionsFrame = lazy(() =>
  import("@/features/assumptions/AssumptionsFrame").then((m) => ({
    default: m.AssumptionsFrame,
  })),
);
const BacktestFrame = lazy(() =>
  import("@/features/backtests/BacktestFrame").then((m) => ({ default: m.BacktestFrame })),
);

export default function App() {
  return (
    <AppShell header={<TopBar />}>
      <Suspense fallback={<LoadingPanel label="Loading the frame…" />}>
        <Routes>
          <Route element={<DashboardFrame />} path="/" />
          <Route element={<InspectorFrame />} path="/inspector" />
          <Route element={<InspectorFrame />} path="/inspector/:method" />
          <Route element={<ScenarioFrame />} path="/scenarios" />
          <Route element={<AuditFrame />} path="/audit" />
          <Route element={<SourcesFrame />} path="/sources" />
          <Route element={<DataFrame />} path="/data" />
          <Route element={<AssumptionsFrame />} path="/assumptions" />
          <Route element={<BacktestFrame />} path="/backtests" />
        </Routes>
      </Suspense>
    </AppShell>
  );
}
