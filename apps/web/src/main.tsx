import React from "react";
import ReactDOM from "react-dom/client";

import { CloudConsole, Workbench } from "@rf/workbench-ui";

import { cloudClient } from "./cloud";
import { webClient } from "./client";
import { liveLiveClient, liveWorkbenchClient } from "./live-client";

/**
 * Three surfaces share this build:
 *   `/`        replay workbench (static P0-B evidence, no backend)
 *   `/cloud`   live control-plane console (P5-09)
 *   `/live`    conversation-first workbench wired to the real local sidecar
 *              (served by `tools/live-gateway.mjs`; `?live=1` also selects it)
 *
 * All three use the same component package and the same design tokens; only the
 * data source differs, which is exactly what `WorkbenchClient`/`LiveClient`
 * separate.
 */

const container = document.getElementById("root");
if (!container) {
  throw new Error("#root element is missing");
}

const path = window.location.pathname.replace(/\/+$/, "");
const isCloud = path.endsWith("/cloud");
const isLive =
  path.endsWith("/live") || new URLSearchParams(window.location.search).get("live") === "1";

ReactDOM.createRoot(container).render(
  <React.StrictMode>
    {isCloud ? (
      <CloudConsole api={cloudClient} />
    ) : isLive ? (
      <Workbench client={liveWorkbenchClient} live={liveLiveClient} />
    ) : (
      <Workbench client={webClient} />
    )}
  </React.StrictMode>,
);