/**
 * Inline SVG icon set.
 *
 * A tiny local set instead of an icon package: no extra dependency, no
 * runtime cost, and the icons inherit `currentColor` so they follow the theme.
 */

export type IconName =
  | "dashboard"
  | "inspector"
  | "scenarios"
  | "audit"
  | "sources"
  | "assumptions"
  | "backtest"
  | "sun"
  | "moon"
  | "menu"
  | "search"
  | "external"
  | "warning"
  | "check"
  | "info"
  | "refresh"
  | "download";

const PATHS: Record<IconName, string> = {
  dashboard:
    "M3 3h7v8H3V3zm0 10h7v8H3v-8zm10 0h8v8h-8v-8zM13 3h8v5h-8V3z",
  inspector:
    "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm0 2a5 5 0 1 1 0 10 5 5 0 0 1 0-10zm8.7 14.7-4.2-4.2 1.4-1.4 4.2 4.2-1.4 1.4z",
  scenarios:
    "M4 19h16M6 16V9m4 7V5m4 11v-4m4 4V7",
  audit:
    "M9 3h6l1 2h3v16H5V5h3l1-2zm1.5 8.5 2 2 3.5-4",
  sources:
    "M12 3v10m0 0 4-4m-4 4-4-4M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2",
  assumptions:
    "M4 7h10m4 0h2M4 12h4m4 0h8M4 17h12m4 0h0M14 5v4M8 10v4M16 15v4",
  backtest:
    "M3 12a9 9 0 1 0 3-6.7M3 4v5h5",
  sun: "M12 4V2m0 20v-2m8-8h2M2 12h2m13.7-5.7 1.4-1.4M4.9 19.1l1.4-1.4m0-11.4L4.9 4.9m14.2 14.2-1.4-1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  menu: "M4 6h16M4 12h16M4 18h16",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm5.5 12.5L21 21",
  external: "M14 4h6v6m0-6L10 14M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  warning: "M12 3 2 20h20L12 3zm0 6v5m0 3v.5",
  check: "M4 12l5 5L20 6",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 5v.5m0 3V16",
  refresh:
    "M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5",
  download: "M12 3v11m0 0 4-4m-4 4-4-4M4 19h16",
};

interface IconProps {
  name: IconName;
  className?: string;
  size?: number;
}

export function Icon({ name, className = "", size = 18 }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="none"
      height={size}
      viewBox="0 0 24 24"
      width={size}
      xmlns="http://www.w3.org/2000/svg"
    >
      <path
        d={PATHS[name]}
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={1.7}
      />
    </svg>
  );
}
