import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import ResearchPanel from "../ResearchPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Research() {
  const { live, navigate } = useWorkbench();
  const [projectId] = useState("");

  return (
    <>
      <PageHeader icon="research" title="科研任务" subtitle="阶段化科研运行、指标核验与人工审核点" />
      <PageBody padded={false}>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="科研任务由本机 LangGraph 运行时执行，当前宿主没有可用运行时。"
        />
        {live ? (
          <ResearchPanel live={live} projectId={projectId} onClose={() => navigate("/dashboard")} />
        ) : null}
      </PageBody>
    </>
  );
}
