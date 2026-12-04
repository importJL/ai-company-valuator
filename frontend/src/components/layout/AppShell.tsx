import { NavLink } from "react-router-dom";
import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/Icon";
import { useUiStore } from "@/stores/uiStore";

export interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  description: string;
}

/** The seven frames of the application (PRD FR-4 / FR-5). */
export const NAV_ITEMS: NavItem[] = [
  {
    to: "/",
    label: "Dashboard",
    icon: "dashboard",
    description: "Football field, distribution, sensitivity, peers",
  },
  {
    to: "/inspector",
    label: "Method Inspector",
    icon: "inspector",
    description: "Formula, derivation and provenance per method",
  },
  {
    to: "/scenarios",
    label: "Scenario Studio",
    icon: "scenarios",
    description: "Bull / base / bear with probability weights",
  },
  {
    to: "/audit",
    label: "Audit Trail",
    icon: "audit",
    description: "Immutable run records and dataset versions",
  },
  {
    to: "/sources",
    label: "Source Health",
    icon: "sources",
    description: "Success rate, p95 latency, staleness, credentials",
  },
  {
    to: "/data",
    label: "Data Catalog",
    icon: "audit",
    description: "Companies, facts and datasets in the local store",
  },
  {
    to: "/assumptions",
    label: "Assumption Library",
    icon: "assumptions",
    description: "Sector defaults, ERP vintage, tax rates",
  },
  {
    to: "/backtests",
    label: "Backtest Console",
    icon: "backtest",
    description: "Ensemble vs realised outcomes",
  },
];

interface SidebarProps {
  onNavigate?: () => void;
}

export function Sidebar({ onNavigate }: SidebarProps) {
  const collapsed = useUiStore((state) => state.sidebarCollapsed);

  return (
    <nav
      aria-label="Primary"
      className={`flex h-full flex-col gap-1 border-r border-border bg-surface px-3 py-4 transition-[width] ${
        collapsed ? "w-16" : "w-60"
      }`}
    >
      <div className="mb-4 flex items-center gap-2 px-1">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground">
          <span className="text-sm font-bold">V</span>
        </span>
        {!collapsed ? (
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold">VALOR</div>
            <div className="truncate text-[11px] text-muted">
              Valuation Analytics &amp; Reconciliation
            </div>
          </div>
        ) : null}
      </div>

      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          className={({ isActive }) =>
            `group flex items-center gap-3 rounded-md px-2.5 py-2 text-sm transition-colors ${
              isActive
                ? "bg-accent-soft text-accent-soft-foreground"
                : "text-muted hover:bg-default hover:text-foreground"
            }`
          }
          end={item.to === "/"}
          onClick={onNavigate}
          title={collapsed ? item.label : undefined}
          to={item.to}
        >
          <Icon className="shrink-0" name={item.icon} size={17} />
          {!collapsed ? (
            <span className="min-w-0 truncate font-medium">{item.label}</span>
          ) : null}
        </NavLink>
      ))}

      {!collapsed ? (
        <div className="mt-auto rounded-md bg-default px-3 py-2 text-[11px] leading-relaxed text-muted">
          Ranges, not points. Every method contributes or is reported with a
          reason — nothing is dropped silently.
        </div>
      ) : null}
    </nav>
  );
}

interface AppShellProps {
  children: ReactNode;
  header?: ReactNode;
}

export function AppShell({ children, header }: AppShellProps) {
  const collapsed = useUiStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useUiStore((state) => state.toggleSidebar);

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <div className="hidden md:block">
        <Sidebar />
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-border bg-background/95 px-4 py-3 backdrop-blur">
          <button
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            className="rounded-md p-2 text-muted hover:bg-default hover:text-foreground"
            onClick={toggleSidebar}
            type="button"
          >
            <Icon name="menu" size={18} />
          </button>
          <div className="min-w-0 flex-1">{header}</div>
        </header>
        <main className="valor-scroll flex-1 px-4 py-5 lg:px-6">
          <div className="mx-auto w-full max-w-[1500px]">{children}</div>
        </main>
      </div>
    </div>
  );
}
