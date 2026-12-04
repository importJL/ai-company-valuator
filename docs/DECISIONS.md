# VALOR — Architecture Decision Records

Each decision records the **context** (what was verified and where), the **decision**, the
**consequences**, and — where relevant — how to reverse it.

---

## D-1 · Frontend moves from React 18 to React 19

**Status:** proposed — needs a stakeholder sign-off.

**Context.** The PRD's stack line says *"React 18 + Vite + TypeScript (frontend)"* and the
directive is to use HeroUI. HeroUI's current release line is **v3.2.8**, and its published
peer dependencies are:

```json
{ "react": ">=19.0.0", "react-dom": ">=19.0.0", "tailwindcss": ">=4.0.0" }
```

The v3 quick-start page states the requirement verbatim: *"React 19+, Tailwind CSS v4"*. The
last React-18-compatible line is **HeroUI v2.8.10**, which needs `framer-motion`, the
`heroui()` Tailwind plugin, a `tailwind.config.js` content glob and a `HeroUIProvider` — and
whose documentation URLs now redirect to the v3 docs.

**Decision.** Use **React 19 + Tailwind v4 + HeroUI v3.2.8**, because the mandated UI
library has no React-18 build in its current line and the linked documentation describes
v3. The backend, the API contract and the data model are untouched by this decision.

**Consequences.** React 19 is backward compatible for every other dependency in the PRD.
The one visible API change is that HeroUI components use `onPress` rather than `onClick`, and
that collection items need `id` + `textValue`.

**Reversal.** The frontend is structured so that reversing this is a package change plus a
component-API delta: pin `@heroui/react@2.8.10` + `framer-motion` + Tailwind v3, re-add
`HeroUIProvider` and the `heroui()` plugin, and rename the compound parts back
(`CardBody`, `ModalContent`, `NumberInput`, `Divider`, `Progress`, `MultiSelect`). No change
to the API contract or the data layer.

**Sources.** <https://heroui.com/en/docs/react/getting-started/quick-start> ·
<https://heroui.com/en/docs/react/migration> · npm registry `@heroui/react@3.2.8`.

---

## D-2 · No app provider

**Context.** HeroUI v3 removed `HeroUIProvider`: *"HeroUI v3 does not require a provider, so
no wrapper component is needed."*

**Decision.** The React root is `QueryClientProvider → BrowserRouter → App`. Dark mode uses
HeroUI's own `useTheme` hook, which is documented for plain React apps and handles
`localStorage`, `"system"` resolution and the `dark` class + `data-theme` attribute on
`<html>`.

**Consequences.** One theme controller per app — `next-themes` is deliberately **not**
installed, because two controllers would fight over the `<html>` attributes.

**Sources.** <https://heroui.com/en/docs/react/getting-started/dark-mode> ·
<https://heroui.com/en/docs/react/getting-started/frameworks>.

---

## D-3 · Tailwind v4 CSS-first configuration

**Context.** HeroUI v3's theming is built on Tailwind v4's `@theme` directive. The required
CSS is exactly:

```css
@import "tailwindcss";
@import "@heroui/styles";   /* order matters */
```

**Decision.** No `tailwind.config.js`, no content glob (Tailwind v4 auto-detects sources, and
`@heroui/styles` ships pre-compiled component CSS), and the `@tailwindcss/vite` plugin for the
build.

**Consequences.** Adding a semantic colour follows the documented pattern — define the CSS
variable in `:root` / `.dark`, then map it in `@theme inline`.

**Sources.** <https://heroui.com/en/docs/react/getting-started/theming>.

---

## D-4 · Compound components, not mega-props

**Context.** HeroUI v3 is a ground-up rewrite built on React Aria Components; components
expose their parts through dot notation or named exports.

**Decision.** Every frame is composed from parts (`Card.Header/Card.Title/Card.Content`,
`Table.ScrollContainer/Content/Header/Column/Body/Row/Cell`, `Tabs.ListContainer/List/Tab/Panel`,
`Select.Trigger/Value/Indicator/Popover`). Dot notation is used consistently.

**Consequences.** The v2→v3 renames (`CardBody`→`Card.Content`, `NumberInput`→`NumberField`,
`Divider`→`Separator`, `Progress`→`ProgressBar`, `Text`→`Typography`, `MultiSelect`→`Select`
with `selectionMode="multiple"`) are baked into the scaffold from the start.

---

## D-5 · Semantic design tokens only

**Context.** The v3 theme bridge maps `--accent`, `--surface`, `--background`, `--foreground`,
`--default`, `--muted`, `--success/warning/danger` (+ soft and foreground variants) into
Tailwind. The default-theme contract says: *"Don't hardcode colors, shadows, radii, or
spacing when a token exists"* and *"Don't use color alone to communicate state."*

**Decision.** No literal colour outside `frontend/src/styles/app.css`. Every status is
communicated by colour **and** text (a chip label, an icon, a sentence). The charts read the
same CSS variables, so they follow the theme.

**Consequences.** Light and dark both work without a second stylesheet; the chart palette is
defined once in `lib/echarts.ts`.

---

## D-6 · ECharts core with a hand-written hook

**Context.** The PRD names ECharts. `echarts-for-react` supports React 19 and ECharts 6, but a
~40-line `useECharts` hook removes a dependency and gives explicit control over resize
handling and `setOption` semantics.

**Decision.** `echarts@6` only, with `lib/echarts.ts` registering just the chart and
component types the app uses (bar, line, scatter, grid, legend, tooltip, markLine, canvas).

**Consequences.** A smaller bundle and no wrapper-version drift. The trade-off is that we own
the resize lifecycle.

---

## D-7 · Backend runtime is Python 3.12

**Context.** The PRD requires Python 3.12 for the logic engine. The machine's DeepSeek Harness
bundled interpreter is 3.12 but its hardened runtime cannot load `pydantic_core`'s native
extension (macOS code-signing: *"mapping process and mapped file have different Team IDs"*).

**Decision.** Use the system Python **3.12.7** (pyenv) for the project virtualenv;
`pyproject.toml` pins `requires-python = ">=3.12,<3.13"`.

**Consequences.** The documented venv command uses `~/.pyenv/versions/3.12.7/bin/python3`.

---

## D-8 · Zero paid data in v1, and the licence flags decide the exports

**Context.** Every candidate free source was probed live (see
[`SOURCE_REGISTRY.md`](./SOURCE_REGISTRY.md)). Findings that changed the design: the Treasury
CSV endpoint 404s, FRED's terms forbid caching and AI/ML use, Stooq is bot-walled, the FMP
demo key is dead, Nasdaq Data Link's free tier is retired, DefiLlama forbids commercial use
and CoinGecko forbids redistribution.

**Decision.** The registry ships only sources whose licence permits the use VALOR makes of
them. Sources whose terms forbid redistribution carry `redistribute: false`, and the export
writers (NFR-7) drop any derived figure that depends on them. Damodaran is used as
*assumptions* (sector default WACC, ERP vintage), not as exportable source values. FRED moves
to `paid_reserved`; Treasury + World Bank replace it.

**Consequences.** The risk-free rate and the macro series are still fully free and
redistributable. Equity prices are the weak link — they come from a throttled,
non-redistributable source with a `STALE` fallback, and a paid slot is reserved rather than
pretending a free tier exists.

---

## D-9 · Vite 7 instead of Vite 8

**Status:** accepted for this environment.

**Context.** HeroUI's official Vite template pins Vite 8, which builds with **Rolldown**. On
this machine the Rolldown native binding fails to load (`Cannot find module
'@rolldown/binding-darwin-universal'`), and after downgrading, Rollup's native module hits
the macOS code-signing conflict with the harness-bundled Node.

**Decision.** Pin `vite@^7.3.8` with `@vitejs/plugin-react@^5.1.0` (Rollup-based, no
Rolldown) and build with a locally installed Node (`/opt/homebrew/bin/node`).

**Consequences.** The build is reproducible here. When the environment is normalised (a
signed Node matching the prebuilt binaries), Vite 8 can be restored by bumping the two
devDependencies — no application code changes.

---

## D-10 · The consensus factor measures agreement with the consensus point

**Status:** accepted — a deliberate, documented deviation from the literal PRD wording.

**Context.** PRD B8 defines `C_cons` as *"consensus: overlap of P25–P75 intervals"*. A
strict intersection-over-union is zero whenever two methods disagree at all — and the PRD's
own worked example (§B11) contains exactly that case (cost approach 1.05B vs DCF 1.78B) while
reporting a confidence of **0.71**.

**Decision.** Measure the consensus as the **weighted share of methods whose P25–P75 interval
contains the consensus point** (the reconciled weighted median), and keep the raw
intersection-over-union as the `C_iou` diagnostic.

**Consequences.** The confidence score behaves as the PRD's example implies — a cost floor far
below the consensus reduces the score but does not zero it. The formula itself
(`^0.4 · ^0.2 · ^0.2 · ^0.2`) is unchanged.

---

## D-11 · Stacking falls back to BMA when no meta-learner is trained

**Context.** PRD B6 selects `"stacking"` when ≥ 200 labelled outcomes exist. The LightGBM
quantile models are a P4 deliverable.

**Decision.** When the selection lands on `stacking` but no validated meta-learner artefact
is available, the reconciler falls back to BMA pooling and says so in
`diagnostics.note`. This is PRD B12 principle 5 — *"calibration over elegance"* — applied to
the algorithm choice itself.

---

## D-12 · The demo fixture path is part of the product surface, not a mock

**Context.** The seven frames must render without a network path to every vendor (and the
P0 gate, "≥95 % of required inputs resolve", is measured against live sources, not fixtures).

**Decision.** The backend ships a deterministic offline fixture (`app/data/demo.py`) behind
the *same* service path — the cascade, the engines and the ensemble all run normally; only
the extractors are stubbed. The fixture is the seed of the first paint and the substrate of
the golden tests.

**Consequences.** The UI is always demonstrable, the tests never touch the network, and the
live path is the same code with different extractors bound.
