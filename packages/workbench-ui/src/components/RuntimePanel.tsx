/**
 * P7/F4: startup diagnostics.
 *
 * Everything here is observability: the interpreter the shell resolved, whether the
 * sidecar answered its ready ticket, where the workspace lives, and the last error.
 * No credential material is requested, and none is displayed - the panel only
 * reports whether an API key is *present*, never its value.
 */

import { useCallback, useEffect, useState } from "react";

import type { Bootstrap, RuntimeInfo, WorkbenchClient } from "../../../contracts/ts/index";
import { tStatic, useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { StatusBadge } from "./ui/Data";

interface RuntimePanelProps {
  client: WorkbenchClient;
  boot: Bootstrap | null;
  onClose: () => void;
  onRefresh: () => void;
}

const STATUS_LABEL: Record<string, string> = {
  live: "rdp.statusLive",
  failed: "rdp.statusFailed",
  initializing: "rdp.statusInit",
  replay: "rdp.statusReplay",
};

function stamp(unix: number | undefined): string {
  if (!unix) return "—";
  const date = new Date(unix * 1000);
  return `${date.toLocaleDateString()} ${date.toLocaleTimeString()}`;
}

export default function RuntimePanel({ client, boot, onClose, onRefresh }: RuntimePanelProps) {
  const t = useT();
  const [info, setInfo] = useState<RuntimeInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [retrying, setRetrying] = useState<string | null>(null);

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const runtime = await client.runtimeInfo?.();
      if (runtime) setInfo(runtime);
      else setError(tStatic("rdp.noDiagnostics"));
    } catch (failure) {
      setError(client.errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }, [client]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const retry = async () => {
    setRetrying(tStatic("rdp.retrying"));
    try {
      const result = await client.retrySidecar?.();
      setRetrying(result?.ok ? null : String(result?.error ?? tStatic("rdp.startFailed")));
      onRefresh();
      await load();
    } catch (failure) {
      setRetrying(client.errorMessage(failure));
    }
  };

  const status = info?.status ?? boot?.app.mode ?? "initializing";
  const runtime = info?.runtime ?? boot?.app.runtime ?? null;
  const sidecar = info?.sidecar ?? boot?.sidecar ?? null;
  const failureText = info?.error ?? boot?.sidecarError ?? null;

  return (
    <div className="thesis-overlay runtime-overlay" role="dialog" aria-modal="true" aria-label={t("rdp.title")}>
      <header className="thesis-head">
        <div>
          <strong>{t("rdp.title")}</strong>
          <span className="thesis-sub">{t("rdp.subtitle")}</span>
        </div>
        <div className="thesis-actions">
          <Button size="sm" variant="secondary" onClick={() => void load()} disabled={busy}>{t("rdp.refresh")}</Button>
          <Button size="sm" variant="secondary" onClick={() => void retry()} disabled={busy}>{t("rdp.retryStart")}</Button>
          <Button size="sm" variant="secondary" onClick={onClose}>{t("rdp.close")}</Button>
        </div>
      </header>

      <section className="runtime-body">
        <dl className="runtime-grid">
          <dt>{t("rdp.state")}</dt>
          <dd>
            <StatusBadge
              tone={status === "live" ? "ok" : status === "failed" ? "bad" : "mute"}
              label={t(STATUS_LABEL[status] ?? status)}
            />
          </dd>

          <dt>{t("rdp.pythonPath")}</dt>
          <dd><code>{runtime?.pythonPath ?? "—"}</code></dd>

          <dt>{t("rdp.pythonVersion")}</dt>
          <dd>{runtime?.pythonVersion ?? "—"}</dd>

          <dt>{t("rdp.interpreterSource")}</dt>
          <dd>
            {runtime?.source ?? "—"}
            {runtime?.packaged ? t("rdp.sourcePackaged") : runtime?.source === "repository" ? t("rdp.sourceRepo") : ""}
          </dd>

          <dt>PYTHONPATH</dt>
          <dd><code>{runtime?.repo ?? "—"}</code></dd>

          <dt>Sidecar</dt>
          <dd>
            {sidecar
              ? t("rdp.sidecarReady", {
                  pid: sidecar.pid,
                  port: sidecar.port,
                  ready: sidecar.readyMs ? ` · ${sidecar.readyMs} ms` : "",
                })
              : t("rdp.sidecarStopped")}
          </dd>

          <dt>{t("rdp.apiHealth")}</dt>
          <dd>{sidecar ? t("rdp.apiOk") : t("rdp.apiNone")}</dd>

          <dt>{t("rdp.workspaceRoot")}</dt>
          <dd><code>{info?.workspaceRoot ?? boot?.root ?? "—"}</code></dd>

          <dt>{t("rdp.historyStore")}</dt>
          <dd><code>{boot?.store.dir ?? "—"}{boot?.store.degraded ? t("rdp.degraded") : ""}</code></dd>

          <dt>{t("rdp.capturedAt")}</dt>
          <dd>{stamp(info?.capturedAtUnix)}</dd>

          <dt>DEEPSEEK_API_KEY</dt>
          <dd>{info?.apiKeyPresent ? t("rdp.keySet") : t("rdp.keyMissing")}</dd>

          <dt>{t("rdp.shellVersion")}</dt>
          <dd>v{boot?.app.version ?? "—"} · {boot?.app.shell ?? "tauri2"}</dd>
        </dl>

        {(!runtime || runtime.attempts?.length > 0) && (
          <div className="runtime-attempts">
            <strong>{t("rdp.attempts")}</strong>
            <ul>
              {(runtime?.attempts ?? []).map((attempt, index) => (
                <li key={index}><code>{JSON.stringify(attempt)}</code></li>
              ))}
              {!runtime && <li>{t("rdp.noAttempts")}</li>}
            </ul>
          </div>
        )}

        {failureText && (
          <pre className="runtime-error">{failureText}</pre>
        )}
        {retrying && <p className="thesis-hint">{retrying}</p>}
        {error && <pre className="runtime-error">{error}</pre>}
      </section>
    </div>
  );
}
