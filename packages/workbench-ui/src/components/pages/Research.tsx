import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import ResearchPanel from "../ResearchPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Research() {
  const { live, navigate } = useWorkbench();
  const t = useT();
  const [projectId] = useState("");

  return (
    <>
      <PageHeader icon="research" title={t("rs.title")} subtitle={t("rs.subtitle")} />
      <PageBody padded={false}>
        <LiveGuard
          live={Boolean(live)}
          title={t("rs.needRuntime")}
          message={t("rs.needRuntimeMsg")}
        />
        {live ? (
          <ResearchPanel live={live} projectId={projectId} onClose={() => navigate("/dashboard")} />
        ) : null}
      </PageBody>
    </>
  );
}
