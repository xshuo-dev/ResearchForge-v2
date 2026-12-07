import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import MarketPanel from "../MarketPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Market() {
  const { live, navigate } = useWorkbench();
  const t = useT();

  return (
    <>
      <PageHeader icon="market" title={t("mk.title")} subtitle={t("mk.subtitle")} />
      <PageBody padded={false}>
        <LiveGuard live={Boolean(live)} title={t("mk.needRuntime")} message={t("mk.needRuntimeMsg")} />
        {live ? <MarketPanel live={live} onClose={() => navigate("/dashboard")} /> : null}
      </PageBody>
    </>
  );
}
