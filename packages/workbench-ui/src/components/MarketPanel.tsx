import { useCallback, useEffect, useRef, useState } from "react";

import type { LiveClient, MarketEntry } from "@rf/contracts";

import { formatBytes } from "../lib/format";
import { useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { EmptyState, LoadingState, StatusBadge } from "./ui/Data";
import { useModalFocus } from "./ui/Overlay";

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
  const t = useT();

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

  const panelRef = useRef<HTMLDivElement>(null);
  // Escape, focus trap and scroll lock shared with Dialog.
  useModalFocus(panelRef, onClose);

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
    <div className="overlay live-overlay" role="dialog" aria-modal="true" aria-label={t("mk.overlayAria")} onClick={onClose}>
      <div className="overlay-panel market-panel" ref={panelRef} tabIndex={-1} onClick={(event) => event.stopPropagation()}>
        <header className="overlay-head">
          <div>
            <div className="overlay-title">{t("mk.title")}</div>
            <div className="overlay-meta">
              {t("mk.catalogLine", {
                sign: verified ? t("mk.signVerified") : t("mk.signUnverified"),
                n: entries.length,
                note: t("mk.catalogNote"),
              })}
            </div>
          </div>
          <div className="editor-actions">
            <Button size="sm" variant="secondary" onClick={() => void refresh()}>
              {t("mk.refresh")}
            </Button>
            <Button size="sm" variant="secondary" onClick={onClose}>
              {t("mk.close")}
            </Button>
          </div>
        </header>

        {error ? <div className="preview-notice tone-bad">{error}</div> : null}
        {!verified && !error ? (
          <div className="preview-notice">
            {t("mk.unverifiedWarn")}
          </div>
        ) : null}
        {notice ? <div className="preview-notice">{notice}</div> : null}

        {loading ? (
          <LoadingState label={t("mk.loading")} />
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
                      label={entry.installed ? (entry.installedState ?? t("mk.installed")) : t("mk.notInstalled")}
                    />
                    <StatusBadge
                      tone={entry.available ? "ok" : "bad"}
                      label={entry.available ? `${formatBytes(entry.bytes)}` : t("mk.archiveMissing")}
                    />
                  </div>
                </div>
                <p className="market-entry-body">{entry.description}</p>
                <div className="market-entry-foot">
                  <code className="market-digest">{(entry.digest ?? "").slice(0, 16)}…</code>
                  <span className="market-perms">
                    {entry.permissions.length ? t("mk.permissions", { list: entry.permissions.join(", ") }) : t("mk.noPermissions")}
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
                          return t("mk.installedMsg", { name: result.entry.name, version: result.entry.version });
                        })
                      }
                    >
                      {busy?.id === entry.id && busy.action === "install" ? t("mk.installing") : t("mk.install")}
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
                            return entry.installedState === "enabled" ? t("mk.disabled") : t("mk.enabled");
                          })
                        }
                      >
                        {entry.installedState === "enabled" ? t("mk.disable") : t("mk.enable")}
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={busy !== null}
                        onClick={() =>
                          void run(entry.id, "remove", async () => {
                            await live.removeMarket(entry.id);
                            return t("mk.removed", { name: entry.name });
                          })
                        }
                      >
                        {t("mk.remove")}
                      </Button>
                    </>
                  )}
                </div>
              </article>
            ))}
            {!entries.length ? <EmptyState icon="market" title={t("mk.emptyTitle")} message={t("mk.emptyMsg")} /> : null}
          </div>
        )}

        <footer className="overlay-foot">
          {t("mk.securityNote")}
        </footer>
      </div>
    </div>
  );
}
