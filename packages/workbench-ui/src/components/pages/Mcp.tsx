import { useEffect, useState } from "react";
import type { McpStatus, McpServerStatus } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { useT } from "../../lib/i18n";
import { PageBody, PageHeader, PageGrid, DevStatus } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Dialog, ConfirmDialog } from "../ui/Overlay";
import { Field, Input, Select } from "../ui/Form";

/**
 * MCP page.
 *
 * The LiveClient contract exposes MCP status read-only (`mcpStatus`), so
 * server configuration is stored locally in localStorage and surfaced here as
 * the operator's intent; the sidecar's own config file remains the source of
 * truth for actual connections. Removing a server only edits this local list.
 */

interface LocalServer {
  id: string;
  name: string;
  transport: "stdio" | "http";
  command?: string;
  args?: string[];
  url?: string;
}

const CONFIG_KEY = "rf-mcp-servers";

function loadServers(): LocalServer[] {
  try {
    const raw = window.localStorage.getItem(CONFIG_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item): item is LocalServer =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as LocalServer).id === "string" &&
        typeof (item as LocalServer).name === "string" &&
        ((item as LocalServer).transport === "stdio" || (item as LocalServer).transport === "http"))
      .map((item) => ({
        id: item.id,
        name: item.name,
        transport: item.transport,
        command: item.command,
        args: item.args,
        url: item.url,
      }));
  } catch {
    return [];
  }
}

function saveServers(servers: LocalServer[]): void {
  try {
    window.localStorage.setItem(CONFIG_KEY, JSON.stringify(servers));
  } catch {
    /* storage may be unavailable; edits stay in memory only */
  }
}

export default function Mcp() {
  const { client, notify, navigate } = useWorkbench();
  const t = useT();

  const mcp = useAsync(
    () => (client.mcpStatus ? client.mcpStatus() : Promise.resolve<McpStatus>({ servers: [], live: [] })),
    [Boolean(client.mcpStatus)],
  );

  const data: McpStatus = mcp.data ?? { servers: [], live: [] };

  const [servers, setServers] = useState<LocalServer[]>(() => loadServers());
  const [editing, setEditing] = useState<LocalServer | null>(null);
  const [removing, setRemoving] = useState<LocalServer | null>(null);

  useEffect(() => {
    if (!servers.length) return;
    saveServers(servers);
  }, [servers]);

  const serverTone = (server: McpServerStatus): "ok" | "warn" | "mute" =>
    server.running ? "ok" : server.tools.length ? "warn" : "mute";

  const addOrUpdate = (next: LocalServer) => {
    const exists = servers.some((item) => item.id === next.id);
    setServers((current) => {
      const list = exists
        ? current.map((item) => (item.id === next.id ? next : item))
        : [...current, next];
      saveServers(list);
      return list;
    });
    setEditing(null);
    notify({
      tone: "info",
      title: exists ? t("mcp.serverUpdated") : t("mcp.serverAdded"),
      message: t("mcp.addedMsg", { name: next.name, action: exists ? t("mcp.updatedAction") : t("mcp.joinedAction") }),
    });
  };

  const remove = (target: LocalServer) => {
    setServers((current) => {
      const list = current.filter((item) => item.id !== target.id);
      saveServers(list);
      return list;
    });
    setRemoving(null);
    notify({ tone: "info", title: t("mcp.toastRemoved"), message: `「${target.name}」${t("mcp.toastRemovedNote")}` });
  };

  return (
    <>
      <PageHeader
        icon="mcp"
        title={t("mcp.title")}
        subtitle={t("mcp.subtitle")}
        actions={
          <Button icon="plus" onClick={() => setEditing({ id: "", name: "", transport: "stdio", command: "", args: [], url: "" })}>
            {t("mcp.addServer")}
          </Button>
        }
      />
      <PageBody>
        {!client.mcpStatus ? (
          <DevStatus
            icon="mcp"
            title={t("mcp.hostNotImplemented")}
            message={t("mcp.hostNotImplementedMsg")}
            hint={t("mcp.hostNotImplementedHint")}
          />
        ) : mcp.loading ? (
          <LoadingState label={t("mcp.readingServers")} />
        ) : mcp.error ? (
          <ErrorState message={mcp.error} onRetry={mcp.reload} />
        ) : (
          <>
            <PageGrid cols={3}>
              <DataCard title={t("mcp.serversCard")} icon="mcp" subtitle={`${data.servers.length} ${t("mcp.serversConfigured")}`}>
                {data.servers.length || servers.length ? (
                  <ul className="rf-mcp-list">
                    {data.servers.map((server) => (
                      <li key={server.id} className="rf-mcp-item">
                        <div className="rf-mcp-main">
                          <StatusBadge tone={serverTone(server)} label={server.transport} dot />
                          <span className="rf-mcp-name">{server.name}</span>
                          <span className="rf-mcp-meta">{server.id} · {server.tools.length} {t("mcp.toolCountSuffix")}</span>
                        </div>
                        <span className="rf-mcp-actions">
                          <StatusBadge tone={server.running ? "ok" : "mute"} label={server.running ? t("mcp.running") : t("mcp.notConnected")} />
                          <Button
                            size="sm"
                            
                            icon="trash"
                            onClick={() => setRemoving({ id: server.id, name: server.name, transport: server.transport as "stdio" | "http" })}
                          >
                            {t("mcp.remove")}
                          </Button>
                        </span>
                      </li>
                    ))}
                    {servers
                      .filter((item) => !data.servers.some((server) => server.id === item.id))
                      .map((item) => (
                        <li key={item.id} className="rf-mcp-item">
                          <div className="rf-mcp-main">
                            <StatusBadge tone="mute" label={item.transport} dot />
                            <span className="rf-mcp-name">{item.name}</span>
                            <span className="rf-mcp-meta">{t("mcp.localConfig")}</span>
                          </div>
                          <span className="rf-mcp-actions">
                            <StatusBadge tone="mute" label={t("mcp.pendingRestart")} />
                            <Button
                              size="sm"
                              
                              icon="trash"
                              onClick={() => setRemoving(item)}
                            >
                              {t("mcp.remove")}
                            </Button>
                          </span>
                        </li>
                      ))}
                  </ul>
                ) : (
                  <EmptyState icon="mcp" title={t("mcp.emptyTitle")} message={t("mcp.emptyMessage")} />
                )}
              </DataCard>

              <DataCard title={t("mcp.liveSessions")} icon="plug" subtitle={`${data.live.length} ${t("mcp.liveChannels")}`}>
                {data.live.length ? (
                  <ul className="rf-kv-list">
                    {data.live.map((id) => (
                      <li key={id}><span>{id}</span><strong>{t("mcp.liveActive")}</strong></li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="plug" title={t("mcp.liveEmptyTitle")} message={t("mcp.liveEmptyMessage")} />
                )}
              </DataCard>

              <DataCard title={t("mcp.summaryCard")} icon="chart" subtitle={t("mcp.summarySub")}>
                <ul className="rf-kv-list">
                  <li><span>{t("mcp.summaryServers")}</span><strong>{data.servers.length}</strong></li>
                  <li><span>{t("mcp.summaryRunning")}</span><strong>{data.servers.filter((server) => server.running).length}</strong></li>
                  <li><span>{t("mcp.summaryTools")}</span><strong>{data.servers.reduce((sum, server) => sum + server.tools.length, 0)}</strong></li>
                  <li><span>{t("mcp.summaryChannels")}</span><strong>{data.live.length}</strong></li>
                </ul>
                <div className="rf-card-foot">
                  <Button size="sm" icon="market" onClick={() => navigate("/market")}>{t("mcp.marketLink")}</Button>
                </div>
              </DataCard>
            </PageGrid>

            {data.servers.some((server) => server.tools.length) ? (
              <div className="rf-spacer-md" />
            ) : null}

            {data.servers.map((server) =>
              server.tools.length ? (
                <DataCard key={server.id} title={`${t("mcp.toolsTitle")}${server.name}`} icon="chip" subtitle={`${server.tools.length} ${t("mcp.toolsAvailable")}`}>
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

        <Dialog
          open={Boolean(editing)}
          title={editing && servers.some((item) => item.id === editing.id) ? t("mcp.dialogEditTitle") : t("mcp.dialogAddTitle")}
          onClose={() => setEditing(null)}
          footer={
            <>
              <Button onClick={() => setEditing(null)}>{t("mcp.cancel")}</Button>
              <Button
                disabled={!editing || !editing.name.trim()}
                onClick={() => editing && addOrUpdate(editing)}
              >
                {t("mcp.save")}
              </Button>
            </>
          }
        >
          {editing ? (
            <div className="rf-form-stack">
              <Field label={t("mcp.fieldName")} hint={t("mcp.fieldNameHint")}>
                <Input
                  value={editing.name}
                  placeholder={t("mcp.fieldNamePlaceholder")}
                  onChange={(event) => setEditing({ ...editing, name: event.target.value })}
                />
              </Field>
              <Field label={t("mcp.fieldTransport")}>
                <Select
                  value={editing.transport}
                  onChange={(event) => setEditing({ ...editing, transport: event.target.value as LocalServer["transport"] })}
                >
                  <option value="stdio">{t("mcp.transportStdio")}</option>
                  <option value="http">{t("mcp.transportHttp")}</option>
                </Select>
              </Field>
              {editing.transport === "stdio" ? (
                <>
                  <Field label={t("mcp.fieldCommand")} hint={t("mcp.fieldCommandHint")}>
                    <Input
                      value={editing.command ?? ""}
                      placeholder="npx"
                      onChange={(event) => setEditing({ ...editing, command: event.target.value })}
                    />
                  </Field>
                  <Field label={t("mcp.fieldArgs")} hint={t("mcp.fieldArgsHint")}>
                    <Input
                      value={(editing.args ?? []).join(" ")}
                      placeholder="-y @modelcontextprotocol/server-filesystem E:\\data"
                      onChange={(event) =>
                        setEditing({
                          ...editing,
                          args: event.target.value.split(/\s+/).filter(Boolean),
                        })
                      }
                    />
                  </Field>
                </>
              ) : (
                <Field label={t("mcp.fieldUrl")} hint={t("mcp.fieldUrlHint")}>
                  <Input
                    value={editing.url ?? ""}
                    placeholder="http://localhost:3000/mcp"
                    onChange={(event) => setEditing({ ...editing, url: event.target.value })}
                  />
                </Field>
              )}
              <p className="rf-form-note">
                {t("mcp.formNote")}
              </p>
            </div>
          ) : null}
        </Dialog>

        <ConfirmDialog
          open={Boolean(removing)}
          title={t("mcp.removeTitle")}
          message={t("mcp.removeMessage", { name: removing?.name ?? "" })}
          confirmLabel={t("mcp.remove")}
          tone="danger"
          onConfirm={() => removing && remove(removing)}
          onCancel={() => setRemoving(null)}
        />
      </PageBody>
    </>
  );
}
