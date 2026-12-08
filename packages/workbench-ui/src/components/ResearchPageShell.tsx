import type { ReactNode } from "react";

interface Props {
  path: string;
  children: ReactNode;
}

/**
 * Layout container for every routed surface.
 *
 * It deliberately renders **no** title or header: each page owns its own
 * `PageHeader` (title, subtitle, actions). Duplicating the header here is what
 * made the shell look cluttered, so this wrapper only supplies width, padding
 * and vertical rhythm.
 */
export default function ResearchPageShell({ path, children }: Props) {
  return (
    <div className="rf-research-shell" data-route={path}>
      <div className="rf-research-body">{children}</div>
    </div>
  );
}
