import { lazy, Suspense, useEffect, useState, type ComponentType } from "react";

import { useT } from "../../lib/i18n";
import type { IconName } from "../../lib/icons";
import { LoadingState } from "../ui/Data";
import { Tabs } from "../ui/Nav";
import { PageBody, PageHeader } from "./Page";

/**
 * A hub groups the surfaces that answer one user question instead of exposing one
 * nav item per backend module. The tab bodies are the existing page components
 * (lazily imported, so chunking is unchanged), which means a hub moves *where* a
 * surface lives without rewriting what it does. The original route keeps working
 * as a deep link — see `LEGACY_ROUTES` in Workbench.
 */

const Research = lazy(() => import("./Research"));const ResearchLoop = lazy(() => import("./ResearchLoop"));
const Workflows = lazy(() => import("./Workflows"));
const Review = lazy(() => import("./Review"));
const QualityGate = lazy(() => import("./QualityGate"));
const Collaboration = lazy(() => import("./Collaboration"));
const Evidence = lazy(() => import("./Evidence"));
const EvidenceGraph = lazy(() => import("./EvidenceGraph"));
const Knowledge = lazy(() => import("./Knowledge"));
const Market = lazy(() => import("./Market"));
const Skills = lazy(() => import("./Skills"));
const Mcp = lazy(() => import("./Mcp"));
const Runtime = lazy(() => import("./Runtime"));
const Usage = lazy(() => import("./Usage"));
const Capabilities = lazy(() => import("./Capabilities"));
const Thesis = lazy(() => import("./Thesis"));
const Writing = lazy(() => import("./Writing"));
interface HubTab {
  id: string;
  label: string;
  Body: ComponentType;
}

interface HubProps {
  /** Tab preselected when the route is a legacy deep link (`/workflows?run=…`). */
  initialTab?: string;
  icon: IconName;
  title: string;
  subtitle: string;
  tabs: HubTab[];
}

function PageHub({ initialTab, icon, title, subtitle, tabs }: HubProps) {
  const t = useT();
  const [tab, setTab] = useState(() => initialTab ?? tabs[0].id);

  // The route can change without unmounting the hub (legacy path -> tab).
  useEffect(() => {
    if (initialTab && tabs.some((item) => item.id === initialTab)) setTab(initialTab);
  }, [initialTab, tabs]);

  const current = tabs.find((item) => item.id === tab) ?? tabs[0];
  const Body = current.Body;

  return (
    <>
      <PageHeader icon={icon} title={title} subtitle={subtitle} />
      <PageBody padded={false}>
        <div className="rf-hub">
          <div className="rf-hub-tabs">
            <Tabs
              items={tabs.map((item) => ({ id: item.id, label: item.label }))}
              value={current.id}
              onChange={setTab}
            />
          </div>
          <div className="rf-hub-body" key={current.id}>
            <Suspense fallback={<LoadingState label={t("wb.pageLoading")} />}>
              <Body />
            </Suspense>
          </div>
        </div>
      </PageBody>
    </>
  );
}

export interface HubEntryProps {
  initialTab?: string;
}

export function ResearchHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="research"
      title={t("hub.research.title")}
      subtitle={t("hub.research.subtitle")}
      tabs={[
        { id: "runs", label: t("hub.research.tabRuns"), Body: Research },
        { id: "loop", label: t("hub.research.tabLoop"), Body: ResearchLoop },
        { id: "workflows", label: t("hub.research.tabWorkflows"), Body: Workflows },
      ]}
    />
  );
}

export function ReviewHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="review"
      title={t("hub.review.title")}
      subtitle={t("hub.review.subtitle")}
      tabs={[
        { id: "review", label: t("hub.review.tabReview"), Body: Review },
        { id: "gate", label: t("hub.review.tabGate"), Body: QualityGate },
        { id: "collaboration", label: t("hub.review.tabCollaboration"), Body: Collaboration },
      ]}
    />
  );
}

export function EvidenceHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="evidence"
      title={t("hub.evidence.title")}
      subtitle={t("hub.evidence.subtitle")}
      tabs={[
        { id: "evidence", label: t("hub.evidence.tabEvidence"), Body: Evidence },
        { id: "graph", label: t("hub.evidence.tabGraph"), Body: EvidenceGraph },
        { id: "knowledge", label: t("hub.evidence.tabKnowledge"), Body: Knowledge },
      ]}
    />
  );
}

export function IntegrationsHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="market"
      title={t("hub.integrations.title")}
      subtitle={t("hub.integrations.subtitle")}
      tabs={[
        { id: "market", label: t("hub.integrations.tabMarket"), Body: Market },
        { id: "skills", label: t("hub.integrations.tabSkills"), Body: Skills },
        { id: "mcp", label: t("hub.integrations.tabMcp"), Body: Mcp },
      ]}
    />
  );
}

export function RuntimeHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="runtime"
      title={t("hub.runtime.title")}
      subtitle={t("hub.runtime.subtitle")}
      tabs={[
        { id: "diagnostics", label: t("hub.runtime.tabDiagnostics"), Body: Runtime },
        { id: "usage", label: t("hub.runtime.tabUsage"), Body: Usage },
        { id: "capabilities", label: t("hub.runtime.tabCapabilities"), Body: Capabilities },
      ]}
    />
  );
}

export function ThesisHub({ initialTab }: HubEntryProps) {
  const t = useT();
  return (
    <PageHub
      initialTab={initialTab}
      icon="thesis"
      title={t("hub.thesis.title")}
      subtitle={t("hub.thesis.subtitle")}
      tabs={[
        { id: "thesis", label: t("hub.thesis.tabThesis"), Body: Thesis },
        { id: "writing", label: t("hub.thesis.tabWriting"), Body: Writing },
      ]}
    />
  );
}

export default PageHub;
