# VALOR — Frontend Architecture

**Stack:** React 19 · Vite 7 · TypeScript 5.9 · **Tailwind CSS v4** · **HeroUI v3** ·
TanStack Query 5 · Zustand 5 · ECharts 6 · KaTeX 0.19 · React Router 7

The PRD names the stack (`React 18 + Vite + TS`, `TanStack Query · Zustand · AG Grid ·
ECharts · KaTeX`) and requires the UI to be built with HeroUI. Two deliberate deviations are
documented in [`DECISIONS.md`](./DECISIONS.md) — **D-1** (React 19, forced by HeroUI v3) and
**D-9** (Vite 7 instead of Vite 8, for a working native build on macOS).

---

## 1. Route map — the seven frames

| Route | Frame | PRD | What it shows |
|---|---|---|---|
| `/` | **Valuation Dashboard** | FR-4.1 | headline distribution, football field, histogram, tornado, peer scatter, method table, **data-readiness panel**, diagnostics |
| `/inspector`, `/inspector/:method` | **Method Inspector** | FR-4.2 | KaTeX formula, substituted numbers, step derivation, driver elasticity, input provenance, diagnostics |
| `/scenarios` | **Scenario Studio** | FR-4.3 | bull/base/bear with probability weights, Monte Carlo settings, First Chicago preview |
| `/audit` | **Audit Trail** | FR-4.4 | run record (hashes, dataset version, seed, engine versions, operator), source-attempt log, audit entries |
| `/sources` | **Source Health** | FR-5.1 | the registry as data: tier, TTL, rate limit, licence, redistribution flag |
| `/assumptions` | **Assumption Library** | FR-5.2 | working assumption set + versioned sector defaults |
| `/backtests` | **Backtest Console** | FR-5.3 | MAPE, skill vs best single, coverage, sharpness, per-method baselines |

Every frame is a **frame**: it renders the live API contract, not a mock. The scaffold ships
with a deterministic offline fixture path in the backend so all seven frames are populated
without network access to any vendor.

---

## 2. Directory layout

```
src/
├── main.tsx                 QueryClientProvider → BrowserRouter → App
├── App.tsx                  AppShell + routes
├── styles/app.css           @import "tailwindcss" → @import "@heroui/styles" → theme tokens
├── types/api.ts             TypeScript mirror of the backend contract
├── lib/
│   ├── api.ts               typed fetch wrapper + run-stream URL builder
│   ├── format.ts            money / percent / latency / confidence-band helpers
│   ├── echarts.ts           useECharts hook + the HeroUI-token chart palette
│   └── katex.tsx            <Formula> renderer for the Method Inspector
├── hooks/useValorData.ts    TanStack Query hooks (sources, methods, company, valuation, run, backtest)
├── stores/
│   ├── uiStore.ts           selected method, theme, sidebar (persisted)
│   └── scenarioStore.ts     scenario draft + assumption overrides (persisted)
├── components/
│   ├── layout/AppShell.tsx  sidebar + header + scroll container
│   ├── layout/TopBar.tsx    company, as-of date, run button, theme toggle
│   └── ui/                  StatTile · ProvenanceChip · MethodTable · SectionCard · EmptyState · Icon
└── features/
    ├── dashboard/           DashboardFrame + charts (football field, histogram, tornado, peer scatter)
    ├── inspector/           InspectorFrame
    ├── scenarios/           ScenarioFrame
    ├── audit/               AuditFrame
    ├── sources/             SourcesFrame
    ├── assumptions/         AssumptionsFrame
    └── backtests/           BacktestFrame
```

---

## 3. State model

| State | Owner | Why |
|---|---|---|
| Server state (runs, registry, coverage matrix) | **TanStack Query** | caching, invalidation and background refresh out of the box; the run button invalidates the valuation key |
| View state (selected method, theme, sidebar) | **Zustand** (`uiStore`) | must survive navigation between frames |
| Draft state (scenarios, assumptions) | **Zustand** (`scenarioStore`) | edited locally, committed into a run |
| Transient state (hover, open menus) | component state | never global |

Server state is never duplicated into Zustand; the two meet only at the frame boundary.

---

## 4. Design system — HeroUI v3 rules applied

The implementation follows the ten official design principles and the default-theme contract.

1. **Semantic intent over visual style** — `variant="primary|secondary|tertiary|outline|ghost|danger"`,
   never `solid|flat|bordered`. One `primary` action per context.
2. **Accessibility as a foundation** — HeroUI v3 is built on React Aria Components: ARIA
   attributes, keyboard navigation and focus management come from the library, not from us.
3. **Composition over configuration** — every frame is composed from compound parts
   (`Card.Header/Card.Title/Card.Content`, `Table.ScrollContainer/Content/Header/Body/Row/Cell`,
   `Tabs.ListContainer/List/Tab/Panel`, `Select.Trigger/Value/Indicator/Popover`).
4. **Progressive disclosure** — a KPI tile first, the drill-down second; the diagnostics are
   behind an accordion.
5. **Predictable behaviour** — `size="sm|md|lg"` everywhere; `className` for every visual
   override; `onPress` (not `onClick`) on HeroUI components.
6. **Type safety** — every frame is typed against the generated API contract; `strict: true`,
   `noUnusedLocals`, `noUnusedParameters`.
7. **Separation of styles and logic** — colours come from HeroUI's semantic tokens
   (`bg-surface`, `text-muted`, `bg-accent-soft`, `border-border`, `shadow-surface`); the only
   literal colours in the codebase are inside `styles/app.css`.
8. **Developer experience** — one typed API client, one query-key registry, one format module.
9. **Complete customisation** — the theme is CSS variables in `styles/app.css`; light and dark
   both work through the `.dark` class and the `data-theme` attribute.
10. **Open and extensible** — `components/ui/` wraps the design system so a future rebrand is
    a change in one folder.

### Theme tokens in use

| Token | Class | Used for |
|---|---|---|
| `--background` / `--foreground` | `bg-background text-foreground` | the page canvas |
| `--surface` | `bg-surface` | cards, sidebar |
| `--muted` | `text-muted` | secondary text, labels |
| `--default` | `bg-default` | chips, wells, formula blocks |
| `--accent` / `--accent-soft` | `bg-accent` `bg-accent-soft` | primary actions, selected rows |
| `--success` `--warning` `--danger` | `text-success` etc. | status, with a text label always present |
| `--border` / `--separator` | `border-border` | dividers only — hierarchy comes from spacing first |
| `--surface-shadow` | `shadow-surface` | elevation on cards |

Dark mode is handled by HeroUI's own `useTheme` hook (exported from `@heroui/react`, intended
for plain React apps): it stores the choice in `localStorage`, resolves `"system"`, and applies
both the `dark` class and `data-theme="dark"` to `<html>`. **No `next-themes`, no provider.**

---

## 5. The run context

The toolbar takes a **real ticker**. Pressing *Value*:

1. resolves the ticker against the locally stored SEC ticker map (refreshing it
   if the ticker is unknown);
2. downloads whatever is missing or stale — the profile, the financial facts,
   the market quote, the benchmark series;
3. calculates on the stored facts, with a forecast derived from the company's
   own history;
4. hands the **acquisition report** to the dashboard, which renders it as the
   **data-readiness panel**: one row per input with its state, source, age, row
   count and — for a failure — the reason.

The panel is deliberately the first thing under the headline: a figure whose
input could not be downloaded must never look as solid as one that could.

```tsx
const { response, setResponse } = useValuationStore();      // the current run
const { data } = useValuation(DEFAULT_COMPANY, asOf);      // the demo fallback
const shown = response ?? data;                            // the live run wins
```

## 6. Chart specifications

| Chart | Library | Specification |
|---|---|---|
| Football field | **SVG** (hand-built) | one row per applicable method; the P10–P90 bar, the point marker, the consolidated band as a background overlay, weight-aware ordering |
| Distribution histogram | **ECharts** | samples the same lognormal mixture the BMA engine fits (one component per method, from its P10/P50/P90), so the browser shape matches the engine exactly; P10/P50/P90 mark lines |
| Tornado | **ECharts** | horizontal bars of ∂V/∂x per driver, sorted by |elasticity|, coloured by sign |
| Peer scatter | **ECharts** | peer multiples with the subject point highlighted |

All four use the HeroUI token palette (`var(--accent)`, `var(--muted)`, …) so they follow the
theme instead of hard-coding colours.

---

## 7. Data-flow example — the dashboard

```
useValuation(companyId, asOf)
   └─ POST /api/valuations
        └─ ValuationResponse { run, briefs, ensemble, provenance, attempts,
                               football_field, details, peers }
             ├─ StatTile row      ← ensemble.{p10,p50,p90,confidence,disagreement}
             ├─ Alert             ← ensemble.narrative
             ├─ FootballFieldChart← football_field.entries + .consolidated
             ├─ DistributionHist. ← briefs + ensemble.method_weights
             ├─ TornadoChart      ← details[method].sensitivities
             ├─ PeerScatterChart  ← peers
             └─ MethodTable       ← briefs + ensemble.method_weights + ensemble.excluded
```

Every number the frame shows is traceable: the method table carries a `ProvenanceChip` per
method, and the chip's tooltip shows the source, the retrieval timestamp, the version hash
and the licence — two clicks from the number (AC-4).

---

## 8. Build and run

```bash
cd frontend
pnpm install
pnpm dev      # http://localhost:5173 — proxies /api to http://127.0.0.1:8000
pnpm build    # tsc -b && vite build
pnpm typecheck
```

> **Use a locally installed Node.** The Node binary bundled with the DeepSeek Harness
> runtime is signed with a different team ID, which macOS refuses when loading Rollup's
> native module (`ERR_DLOPEN_FAILED`). `/opt/homebrew/bin/node` works.

The production bundle is ~1.6 MB (514 kB gzipped), dominated by HeroUI + ECharts. Route-level
`React.lazy` splitting is the first optimisation to apply when the frames grow.
