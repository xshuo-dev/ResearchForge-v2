import React from "react";
import ReactDOM from "react-dom/client";

import { CloudConsole, Workbench } from "@rf/workbench-ui";

import { cloudClient } from "./cloud";
import { webClient } from "./client";

/**
 * Two surfaces share this build:
 *   `/`        replay workbench (static P0-B evidence, no backend)
 *   `/cloud`   live control-plane console (P5-09)
 *
 * Both use the same component package and the same design tokens; only the data
 * source differs, which is exactly what `WorkbenchClient`/`CloudApi` separate.
 */

const container = document.getElementById("root");
if (!container) {
  throw new Error("#root element is missing");
}

const isCloud = window.location.pathname.replace(/\/+$/, "").endsWith("/cloud");

ReactDOM.createRoot(container).render(
  <React.StrictMode>
    {isCloud ? <CloudConsole api={cloudClient} /> : <Workbench client={webClient} />}
  </React.StrictMode>,
);
