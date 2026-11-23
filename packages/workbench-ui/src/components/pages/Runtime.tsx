import { useWorkbench } from "../WorkbenchContext";
import RuntimePanel from "../RuntimePanel";
import { PageBody, PageHeader } from "./Page";

export default function Runtime() {
  const { client, boot, refresh, navigate } = useWorkbench();

  return (
    <>
      <PageHeader icon="runtime" title="运行时" subtitle="侧车进程、Python 解释器与启动诊断" />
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
