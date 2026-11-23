import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import LivePanel from "../LivePanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Workflows() {
  const { live, navigate } = useWorkbench();
  const [, setProjectId] = useState("");

  return (
    <>
      <PageHeader icon="workflow" title="执行工作流" subtitle="启动本机任务与智能体运行，实时观察事件流" />
      <PageBody padded={false}>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="执行工作流依赖本机侧车进程，当前宿主没有可用运行时。" />
        {live ? (
          <LivePanel
            live={live}
            onClose={() => navigate("/dashboard")}
            onOpenFile={() => undefined}
            onProjectChange={setProjectId}
          />
        ) : null}
      </PageBody>
    </>
  );
}
