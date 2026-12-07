import { useState } from "react";

import type { LiveClient, ProjectInfo } from "../../../../contracts/ts/index";
import { useT } from "../../lib/i18n";
import { Button } from "./Button";
import { Input } from "./Form";

/**
 * Attach a folder the operator already has on disk as a project.
 *
 * The folder is registered by the sidecar (one audited `project_attach` event)
 * and every later file operation stays confined to it. A desktop host can offer
 * a native picker; the path input is the fallback that also works in the web
 * build, so the affordance is never a dead button.
 */
export function AttachProject({
  live,
  onAttached,
}: {
  live: LiveClient | null;
  onAttached?: (project: ProjectInfo) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // The Tauri shell injects one of these globals; a plain browser never has them.
  const isDesktop =
    typeof window !== "undefined" &&
    ("__TAURI_INTERNALS__" in window || "__TAURI__" in window);

  const pickFolder = async () => {
    try {
      const { open } = await import("@tauri-apps/plugin-dialog");
      const picked = await open({ directory: true, multiple: false, title: t("attach.pickTitle") });
      if (typeof picked === "string" && picked.trim()) setPath(picked);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    }
  };

  const attach = async () => {
    const root = path.trim();
    if (!live) {
      setError(t("attach.noRuntime"));
      return;
    }
    if (!root) {
      setError(t("attach.needPath"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      const project = await live.createProject(name.trim(), { attachExisting: true, root });
      setOpen(false);
      setPath("");
      setName("");
      onAttached?.(project);
    } catch (failure) {
      setError(live.errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <Button size="sm" variant="secondary" icon="folder" onClick={() => setOpen(true)} disabled={!live}>
        {t("attach.open")}
      </Button>
    );
  }

  return (
    <div className="rf-attach">
      {/* Desktop gets the native folder chooser; the path input stays as the
          fallback for the web build and for a headless/remote session. */}
      {isDesktop ? (
        <Button size="sm" variant="ghost" icon="folder" onClick={() => void pickFolder()} disabled={busy}>
          {t("attach.pick")}
        </Button>
      ) : null}
      <Input
        value={path}
        onChange={(event) => setPath(event.target.value)}
        placeholder={t("attach.pathPlaceholder")}
        aria-label={t("attach.pathAria")}
        spellCheck={false}
      />
      <Input
        value={name}
        onChange={(event) => setName(event.target.value)}
        placeholder={t("attach.namePlaceholder")}
        aria-label={t("attach.nameAria")}
        spellCheck={false}
      />
      {error ? <p className="rf-attach-error">{error}</p> : null}
      <div className="rf-attach-actions">
        <Button size="sm" variant="primary" icon="folder" onClick={() => void attach()} loading={busy} disabled={!path.trim()}>
          {t("attach.confirm")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setOpen(false);
            setError("");
          }}
          disabled={busy}
        >
          {t("ov.cancel")}
        </Button>
      </div>
    </div>
  );
}

export default AttachProject;
