import { useEffect, useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { setQueryParam, useQueryParam } from "../../lib/router";
import { ThesisPanel } from "../ThesisPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Thesis() {
  const { live, navigate } = useWorkbench();
  const seededProject = useQueryParam("project");
  const [projectId, setProjectId] = useState(seededProject);

  // Keep the URL shareable: selecting a project is reflected in ?project=.
  useEffect(() => setQueryParam("project", projectId), [projectId]);

  return (
    <>
      <PageHeader icon="thesis" title="论文工作台" subtitle="章节编辑、模板编号、文献证据与 Word 导出" />
      <PageBody padded={false}>
        <LiveGuard
          live={Boolean(live)}
          title="需要本地运行时"
          message="论文工作台依赖本机侧车进程读写章节与导出文档。"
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
