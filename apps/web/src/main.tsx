import React from "react";
import ReactDOM from "react-dom/client";

import { Workbench } from "@rf/workbench-ui";

import { webClient } from "./client";

const container = document.getElementById("root");
if (!container) {
  throw new Error("#root element is missing");
}

ReactDOM.createRoot(container).render(
  <React.StrictMode>
    <Workbench client={webClient} />
  </React.StrictMode>,
);
