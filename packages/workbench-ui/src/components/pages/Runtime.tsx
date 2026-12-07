import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import RuntimePanel from "../RuntimePanel";
import { PageBody, PageHeader } from "./Page";

export default function Runtime() {
  const { client, boot, refresh, navigate } = useWorkbench();
  const t = useT();

  return (
    <>
      <PageHeader icon="runtime" title={t("rt.title")} subtitle={t("rt.subtitle")} />
      <PageBody padded={false}>
        <RuntimePanel
          client={client}
          boot={boot}
          onClose={() => navigate("/dashboard")}
          onRefresh={() => void refresh()}
        />
      </PageBody>
    </>
  );
}
