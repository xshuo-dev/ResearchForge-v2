import React from "react";
import ReactDOM from "react-dom/client";

import { Workbench } from "@rf/workbench-ui";

import { liveClient, tauriClient } from "./client";

// Styles are shipped as a separate file (`dist/app.css`, linked from
// index.html) so the bundle stays JS-only and the build needs no CSS plugin.

const container = document.getElementById("root");
if (!container) {
  throw new Error("#root element is missing");
}

ReactDOM.createRoot(container).render(
  <React.StrictMode>
    <Workbench client={tauriClient} live={liveClient} />
  </React.StrictMode>,
);
