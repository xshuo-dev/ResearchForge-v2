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
import { Button } from "./ui/Button";
import { StatusBadge } from "./ui/Data";

interface RuntimePanelProps {
  client: WorkbenchClient;
  boot: Bootstrap | null;
  onClose: () => void;
  onRefresh: () => void;
}

const STATUS_LABEL: Record<string, string> = {
  live: "实时执行已连接",
  failed: "运行时初始化失败",
  initializing: "正在初始化",
  replay: "历史事件回放",
};

function stamp(unix: number | undefined): string {
  if (!unix) return "—";
  const date = new Date(unix * 1000);
  return `${date.toLocaleDateString()} ${date.toLocaleTimeString()}`;
}

export default function RuntimePanel({ client, boot, onClose, onRefresh }: RuntimePanelProps) {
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
      else setError("该宿主没有提供诊断接口");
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
    setRetrying("正在重试…");
    try {
      const result = await client.retrySidecar?.();
      setRetrying(result?.ok ? null : String(result?.error ?? "启动失败"));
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
    <div className="thesis-overlay runtime-overlay" role="dialog" aria-modal="true" aria-label="运行诊断">
      <header className="thesis-head">
        <div>
          <strong>运行诊断</strong>
          <span className="thesis-sub">Python 运行时 · Sidecar · 工作区（不含密钥）</span>
        </div>
        <div className="thesis-actions">
          <Button size="sm" variant="secondary" onClick={() => void load()} disabled={busy}>刷新</Button>
          <Button size="sm" variant="secondary" onClick={() => void retry()} disabled={busy}>重试启动</Button>
          <Button size="sm" variant="secondary" onClick={onClose}>关闭</Button>
        </div>
      </header>

      <section className="runtime-body">
        <dl className="runtime-grid">
          <dt>状态</dt>
          <dd>
            <StatusBadge
              tone={status === "live" ? "ok" : status === "failed" ? "bad" : "mute"}
              label={STATUS_LABEL[status] ?? status}
            />
          </dd>

          <dt>Python 路径</dt>
          <dd><code>{runtime?.pythonPath ?? "—"}</code></dd>

          <dt>Python 版本</dt>
          <dd>{runtime?.pythonVersion ?? "—"}</dd>

          <dt>解释器来源</dt>
          <dd>
            {runtime?.source ?? "—"}
            {runtime?.packaged ? "（随发行包分发）" : runtime?.source === "repository" ? "（源码仓库 .venv）" : ""}
          </dd>

          <dt>PYTHONPATH</dt>
          <dd><code>{runtime?.repo ?? "—"}</code></dd>

          <dt>Sidecar</dt>
          <dd>
            {sidecar
              ? `已就绪 pid ${sidecar.pid} · 127.0.0.1:${sidecar.port}${sidecar.readyMs ? ` · ${sidecar.readyMs} ms` : ""}`
              : "未运行"}
          </dd>

          <dt>API 健康</dt>
          <dd>{sidecar ? "loopback 接口已应答（每启动令牌）" : "无本地 API"}</dd>

          <dt>工作区根</dt>
          <dd><code>{info?.workspaceRoot ?? boot?.root ?? "—"}</code></dd>

          <dt>历史存储</dt>
          <dd><code>{boot?.store.dir ?? "—"}{boot?.store.degraded ? "（降级）" : ""}</code></dd>

          <dt>最近采集</dt>
          <dd>{stamp(info?.capturedAtUnix)}</dd>

          <dt>DEEPSEEK_API_KEY</dt>
          <dd>{info?.apiKeyPresent ? "已设置（值不显示）" : "未设置：Agent 回合不可用"}</dd>

          <dt>Shell 版本</dt>
          <dd>v{boot?.app.version ?? "—"} · {boot?.app.shell ?? "tauri2"}</dd>
        </dl>

        {(!runtime || runtime.attempts?.length > 0) && (
          <div className="runtime-attempts">
            <strong>解释器探测记录</strong>
            <ul>
              {(runtime?.attempts ?? []).map((attempt, index) => (
                <li key={index}><code>{JSON.stringify(attempt)}</code></li>
              ))}
              {!runtime && <li>没有可用记录：见下方错误。</li>}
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
