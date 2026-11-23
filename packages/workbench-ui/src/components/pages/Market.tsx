import { useWorkbench } from "../WorkbenchContext";
import MarketPanel from "../MarketPanel";
import { LiveGuard, PageBody, PageHeader } from "./Page";

export default function Market() {
  const { live, navigate } = useWorkbench();

  return (
    <>
      <PageHeader icon="market" title="扩展中心" subtitle="已签名的扩展目录、权限与安装状态" />
      <PageBody padded={false}>
        <LiveGuard live={Boolean(live)} title="需要本地运行时" message="扩展目录来自本机签名市场，当前宿主没有可用运行时。" />
        {live ? <MarketPanel live={live} onClose={() => navigate("/dashboard")} /> : null}
      </PageBody>
    </>
  );
}
