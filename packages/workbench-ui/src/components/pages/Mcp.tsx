import type { McpStatus, McpServerStatus } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, PageGrid, DevStatus } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";

export default function Mcp() {
  const { client, navigate } = useWorkbench();

  const mcp = useAsync(
    () => (client.mcpStatus ? client.mcpStatus() : Promise.resolve<McpStatus>({ servers: [], live: [] })),
    [Boolean(client.mcpStatus)],
  );

  const data: McpStatus = mcp.data ?? { servers: [], live: [] };

  const serverTone = (server: McpServerStatus): "ok" | "warn" | "mute" =>
    server.running ? "ok" : server.tools.length ? "warn" : "mute";

  return (
    <>
      <PageHeader
        icon="mcp"
        title="MCP 集成"
        subtitle="外部 MCP 服务器的连接状态与工具清单（只读）"
        actions={
          <Button icon="refresh" onClick={() => mcp.reload()} loading={mcp.loading}>
            刷新
          </Button>
        }
      />
      <PageBody>
        {!client.mcpStatus ? (
          <DevStatus
            icon="mcp"
            title="该宿主未实现 MCP 状态接口"
            message="只有拥有本地侧车进程的桌面宿主才会暴露 MCP 服务器状态。"
            hint="Web 回放宿主仅提供运行记录，不提供外部集成状态。"
          />
        ) : mcp.loading ? (
          <LoadingState label="读取 MCP 服务器…" />
        ) : mcp.error ? (
          <ErrorState message={mcp.error} onRetry={mcp.reload} />
        ) : (
          <>
            <PageGrid cols={3}>
              <DataCard title="服务器" icon="mcp" subtitle={`${data.servers.length} 个已配置`}>
                {data.servers.length ? (
                  <ul className="rf-mcp-list">
                    {data.servers.map((server) => (
                      <li key={server.id} className="rf-mcp-item">
                        <div className="rf-mcp-main">
                          <StatusBadge tone={serverTone(server)} label={server.transport} dot />
                          <span className="rf-mcp-name">{server.name}</span>
                          <span className="rf-mcp-meta">{server.id} · {server.tools.length} 个工具</span>
                        </div>
                        <StatusBadge tone={server.running ? "ok" : "mute"} label={server.running ? "运行中" : "未连接"} />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="mcp" title="暂无 MCP 服务器" message="尚未配置外部 MCP 集成。" />
                )}
              </DataCard>

              <DataCard title="活动会话" icon="plug" subtitle={`${data.live.length} 个活跃通道`}>
                {data.live.length ? (
                  <ul className="rf-kv-list">
                    {data.live.map((id) => (
                      <li key={id}><span>{id}</span><strong>活跃</strong></li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="plug" title="暂无活跃会话" message="运行外部工具时会在此显示活跃通道。" />
                )}
              </DataCard>

              <DataCard title="汇总" icon="chart" subtitle="工具与服务器统计">
                <ul className="rf-kv-list">
                  <li><span>服务器</span><strong>{data.servers.length}</strong></li>
                  <li><span>运行中</span><strong>{data.servers.filter((server) => server.running).length}</strong></li>
                  <li><span>工具总数</span><strong>{data.servers.reduce((sum, server) => sum + server.tools.length, 0)}</strong></li>
                  <li><span>活跃通道</span><strong>{data.live.length}</strong></li>
                </ul>
                <div className="rf-card-foot">
                  <Button size="sm" icon="market" onClick={() => navigate("/market")}>扩展中心</Button>
                </div>
              </DataCard>
            </PageGrid>

            {data.servers.some((server) => server.tools.length) ? (
              <div className="rf-spacer-md" />
            ) : null}

            {data.servers.map((server) =>
              server.tools.length ? (
                <DataCard key={server.id} title={`工具 · ${server.name}`} icon="chip" subtitle={`${server.tools.length} 个可用工具`}>
                  <ul className="rf-tool-list">
                    {server.tools.map((tool) => (
                      <li key={tool.name} className="rf-tool-item">
                        <div className="rf-tool-main">
                          <span className="rf-tool-name">{tool.name}</span>
                          <span className="rf-tool-desc">{tool.description}</span>
                          <code className="rf-tool-hash">{tool.schemaHash}</code>
                        </div>
                      </li>
                    ))}
                  </ul>
                </DataCard>
              ) : null,
            )}
          </>
        )}
      </PageBody>
    </>
  );
}
