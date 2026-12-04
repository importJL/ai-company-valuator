/**
 * KaTeX formula rendering for the Method Inspector (PRD FR-4.2).
 *
 * The formulas are rendered server-side in the engine's `derivation` payload;
 * this component only typesets them and keeps the typography consistent with
 * the rest of the UI.
 */

import katex from "katex";
import { useMemo } from "react";

export interface FormulaProps {
  /** TeX source, without the surrounding delimiters. */
  tex: string;
  display?: boolean;
  className?: string;
}

export function Formula({ tex, display = true, className }: FormulaProps) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(tex, {
        displayMode: display,
        throwOnError: false,
        output: "html",
        strict: "ignore",
      });
    } catch {
      return `<code>${tex}</code>`;
    }
  }, [tex, display]);

  return (
    <span
      className={className}
      // KaTeX output is generated locally from a trusted template — no user HTML.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
