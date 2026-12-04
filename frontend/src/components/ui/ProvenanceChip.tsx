import { Chip, Tooltip, Typography } from "@heroui/react";

import type { Provenance } from "@/types/api";

interface ProvenanceChipProps {
  provenance: Provenance | undefined;
  onSelect?: (token: string) => void;
}

/**
 * Provenance chip — the AC-4 affordance.
 *
 * Every displayed number links to its provenance within two clicks: this chip
 * shows the source, the retrieval timestamp and the version hash, and opens the
 * upstream URL.
 */
export function ProvenanceChip({ provenance, onSelect }: ProvenanceChipProps) {
  if (!provenance) {
    return (
      <Chip color="danger" size="sm" variant="soft">
        no provenance
      </Chip>
    );
  }

  const color =
    provenance.confidence === "FRESH"
      ? "success"
      : provenance.confidence === "STALE"
        ? "warning"
        : provenance.confidence === "MANUAL"
          ? "accent"
          : "default";

  return (
    <Tooltip>
      <Tooltip.Trigger>
        <button
          className="inline-flex cursor-pointer"
          onClick={() => onSelect?.(provenance.version_hash)}
          type="button"
        >
          <Chip className="font-mono text-[11px]" color={color} size="sm" variant="soft">
            {provenance.source_id}
          </Chip>
        </button>
      </Tooltip.Trigger>
      <Tooltip.Content>
        <div className="max-w-xs space-y-1 text-xs">
          <Typography className="font-semibold" type="body-xs">
            {provenance.source_id}
          </Typography>
          <p>
            <span className="text-muted">as of</span> {provenance.as_of_date}
          </p>
          <p>
            <span className="text-muted">retrieved</span>{" "}
            {new Date(provenance.retrieval_ts).toLocaleString()}
          </p>
          <p>
            <span className="text-muted">version</span>{" "}
            <span className="font-mono">{provenance.version_hash}</span>
          </p>
          <p>
            <span className="text-muted">confidence</span> {provenance.confidence}
          </p>
          <p>
            <span className="text-muted">licence</span> {provenance.license}
          </p>
          {!provenance.redistribute ? (
            <p className="text-warning">
              Not redistributable — excluded from exports (NFR-7).
            </p>
          ) : null}
          {provenance.url ? (
            <a
              className="inline-flex items-center gap-1 text-accent underline"
              href={provenance.url}
              rel="noreferrer"
              target="_blank"
            >
              open source
            </a>
          ) : null}
        </div>
      </Tooltip.Content>
    </Tooltip>
  );
}
