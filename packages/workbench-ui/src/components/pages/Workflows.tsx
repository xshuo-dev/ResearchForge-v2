import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import LivePanel from "../LivePanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Workflows() {
  const { live, navigate } = useWorkbench();
  const t = useT();

  return (
    <>
      <PageHeader icon="workflow" title={t("wf.title")} subtitle={t("wf.subtitle")} />
      <PageBody padded={false}>
        <LiveGuard live={Boolean(live)} title={t("wf.needRuntime")} message={t("wf.needRuntimeMsg")} />
        {live ? (
          <LivePanel
            live={live}
            onClose={() => navigate("/dashboard")}
            onOpenFile={() => undefined}
          />
        ) : null}
      </PageBody>
    </>
  );
}
