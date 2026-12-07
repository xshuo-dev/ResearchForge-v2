import { useCallback, useEffect, useState } from "react";

import type { LiveClient, MarketEntry } from "@rf/contracts";

import { formatBytes } from "../lib/format";
import { Button } from "./ui/Button";
import { EmptyState, LoadingState, StatusBadge } from "./ui/Data";

interface Props {
  live: LiveClient;
  onClose: () => void;
}

type Busy = { id: string; action: string } | null;

/**
 * The extension centre: a curated catalogue with its publisher, licence and signature status
 * on screen, plus the install / enable / disable / remove controls.
 *
 * Everything displayed here comes from the local sidecar. When the catalogue cannot be
 * verified the panel says so and refuses to install, instead of hiding the problem.
 */
export default function MarketPanel({ live, onClose }: Props) {
  const [entries, setEntries] = useState<MarketEntry[]>([]);
  const [verified, setVerified] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<Busy>(null);

  const refresh = useCallback(async () => {
    try {
      const catalog = await live.listMarket();
      setEntries(catalog.entries);
      setVerified(catalog.verified);
      setError(catalog.error);
    } catch (problem) {
      setError(live.errorMessage(problem));
    } finally {
      setLoading(false);
    }
  }, [live]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function run(id: string, action: string, work: () => Promise<string>) {
    setBusy({ id, action });
    setNotice("");
    try {
      setNotice(await work());
      await refresh();
    } catch (problem) {
      setNotice(live.errorMessage(problem));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="overlay live-overlay" role="dialog" aria-modal="true" aria-label="扩展中心" onClick={onClose}>
      <div className="overlay-panel market-panel" onClick={(event) => event.stopPropagation()}>
        <header className="overlay-head">
          <div>
            <div className="overlay-title">扩展中心</div>
            <div className="overlay-meta">
              目录签名 {verified ? "已验证" : "未验证"} · {entries.length} 个条目 · 安装包与签名来自本地构建，不联网
            </div>
          </div>
          <div className="editor-actions">
            <Button size="sm" variant="secondary" onClick={() => void refresh()}>
              刷新
            </Button>
            <Button size="sm" variant="secondary" onClick={onClose}>
              关闭
            </Button>
          </div>
        </header>

        {error ? <div className="preview-notice tone-bad">{error}</div> : null}
        {!verified && !error ? (
          <div className="preview-notice">
            目录没有通过签名校验：条目可以查看，但安装会被拒绝，直到签发方密钥可用。
          </div>
        ) : null}
        {notice ? <div className="preview-notice">{notice}</div> : null}

        {loading ? (
          <LoadingState label="正在读取目录…" />
        ) : (
          <div className="market-list">
            {entries.map((entry) => (
              <article key={entry.id} className="market-entry">
                <div className="market-entry-head">
                  <div>
                    <div className="market-entry-name">{entry.name}</div>
                    <div className="market-entry-sub">
                      {entry.id} · v{entry.version} · {entry.publisher} · {entry.licence}
                    </div>
                  </div>
                  <div className="market-entry-badges">
                    <StatusBadge
                      tone={entry.installed ? "ok" : "mute"}
                      label={entry.installed ? (entry.installedState ?? "已安装") : "未安装"}
                    />
                    <StatusBadge
                      tone={entry.available ? "ok" : "bad"}
                      label={entry.available ? `${formatBytes(entry.bytes)}` : "归档缺失"}
                    />
                  </div>
                </div>
                <p className="market-entry-body">{entry.description}</p>
                <div className="market-entry-foot">
                  <code className="market-digest">{(entry.digest ?? "").slice(0, 16)}…</code>
                  <span className="market-perms">
                    {entry.permissions.length ? `权限：${entry.permissions.join("、")}` : "无需额外权限"}
                  </span>
                </div>
                <div className="market-entry-actions">
                  {!entry.installed ? (
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={busy !== null || !verified || !entry.available}
                      onClick={() =>
                        void run(entry.id, "install", async () => {
                          const result = await live.installMarket(entry.id, true);
                          return `已安装 ${result.entry.name} ${result.entry.version}`;
                        })
                      }
                    >
                      {busy?.id === entry.id && busy.action === "install" ? "安装中…" : "安装"}
                    </Button>
                  ) : (
                    <>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy !== null}
                        onClick={() =>
                          void run(entry.id, "enable", async () => {
                            await live.setExtensionState(entry.id, entry.installedState === "enabled" ? "disabled" : "enabled");
                            return entry.installedState === "enabled" ? "已停用" : "已启用";
                          })
                        }
                      >
                        {entry.installedState === "enabled" ? "停用" : "启用"}
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={busy !== null}
                        onClick={() =>
                          void run(entry.id, "remove", async () => {
                            await live.removeMarket(entry.id);
                            return `已移除 ${entry.name}`;
                          })
                        }
                      >
                        移除
                      </Button>
                    </>
                  )}
                </div>
              </article>
            ))}
            {!entries.length ? <EmptyState icon="market" title="暂无可用条目" message="安装扩展后会在这里显示。" /> : null}
          </div>
        )}

        <footer className="overlay-foot">
          安装会校验签名目录里的 sha256，解压时的路径逃逸、符号链接与超大归档由安装器拒绝。扩展安装不等于获得执行权限。
        </footer>
      </div>
    </div>
  );
}
