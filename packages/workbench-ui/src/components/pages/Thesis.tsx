import { useEffect, useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { ThesisPanel } from "../ThesisPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Thesis() {
  const { live, navigate } = useWorkbench();
  const t = useT();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  return (
    <>
      <PageHeader icon="thesis" title={t("th.title")} subtitle={t("th.subtitle")} />
      <PageBody padded={false}>
        <LiveGuard
          live={Boolean(live)}
          title={t("th.needRuntime")}
          message={t("th.needRuntimeMsg")}
        />
        {live ? (
          <ThesisPanel
            live={live}
            projectId={projectId}
            onProjectChange={setProjectId}
            onClose={() => navigate("/dashboard")}
          />
        ) : null}
      </PageBody>
    </>
  );
}
