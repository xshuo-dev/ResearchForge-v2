import { useState } from "react";

import type { Preview } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import LivePanel from "../LivePanel";
import DagGraph from "../DagGraph";
import PreviewOverlay from "../PreviewOverlay";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Workflows() {
  const { live, navigate, notify } = useWorkbench();
  const t = useT();

  // Opening a file from the run panel shows the same preview the projects page
  // uses, read through the real client 闁?no placeholder callback.
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewPath, setPreviewPath] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);

  const openFile = async (projectId: string, rel: string) => {
    if (!live) return;
    setPreviewPath(rel);
    setPreviewLoading(true);
    try {
      const result = await live.readProjectFile(projectId, rel);
      setPreview(result);
    } catch (cause) {
      notify({ tone: "bad", title: t("proj.readFileFailed"), message: live.errorMessage(cause) });
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  return (
    <>
      <PageHeader icon="workflow" title={t("wf.title")} subtitle={t("wf.subtitle")} />
      <PageBody padded={false}>
        <LiveGuard live={Boolean(live)} title={t("wf.needRuntime")} message={t("wf.needRuntimeMsg")} />
        {live ? (
          <DagGraph live={live} />
        ) : null}
        {live ? (
          <LivePanel
            live={live}
            onClose={() => navigate("/dashboard")}
            onOpenFile={(projectId, rel) => void openFile(projectId, rel)}
          />
        ) : null}
      </PageBody>

      {(preview || previewLoading) && (
        <PreviewOverlay
          preview={preview}
          path={previewPath}
          loading={previewLoading}
          onClose={() => {
            setPreview(null);
            setPreviewPath("");
          }}
        />
      )}
    </>
  );
}
