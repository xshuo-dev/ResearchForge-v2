import { useEffect, useRef, useState } from "react";

/**
 * Monaco wrapper.
 *
 * The workbench talks to Monaco directly, never to a filesystem: `value` is the
 * only content it shows and `onChange` is the only way text leaves the editor.
 * Diff mode compares the buffer against `original`, which the host supplies from
 * the file it actually read - nothing is inferred here.
 *
 * Monaco is about 2.5 MB of JavaScript and only the file/code preview uses it, so it
 * is imported the first time an editor mounts instead of at startup. Until it arrives
 * the component renders an empty, correctly sized box, so opening a project never
 * waits for an editor nobody has looked at yet.
 */

type Monaco = typeof import("monaco-editor/esm/vs/editor/editor.api");
type StandaloneCodeEditor = import("monaco-editor/esm/vs/editor/editor.api").editor.IStandaloneCodeEditor;
type StandaloneDiffEditor = import("monaco-editor/esm/vs/editor/editor.api").editor.IStandaloneDiffEditor;

let pending: Promise<Monaco> | null = null;

function loadMonaco(): Promise<Monaco> {
  if (!pending) {
    pending = (async () => {
      const [api] = await Promise.all([
        import("monaco-editor/esm/vs/editor/editor.api"),
        // One bundle registers every basic language (python, markdown, shell, json, ...).
        import("monaco-editor/esm/vs/basic-languages/monaco.contribution"),
      ]);      configureWorkers();
      return api;
    })().catch((cause: unknown) => {
      pending = null;
      throw cause;
    });
  }
  return pending;
}

/**
 * No language service is bundled: Python/Markdown/Shell tokenisation runs on the main
 * thread. Monaco still calls this whenever a feature asks for a worker, and it uses the
 * return value as the Worker directly, so an empty real worker is returned.
 *
 * A `blob:` URL is not used on purpose: the desktop shell's content security policy
 * does not allow `blob:` workers. Both build scripts copy a tiny script next to the
 * entry bundle instead, which is same-origin and allowed everywhere.
 */
function configureWorkers(): void {
  const scope = globalThis as unknown as {
    MonacoEnvironment?: { getWorker?: (moduleId: string, label: string) => Worker };
  };
  scope.MonacoEnvironment = {
    getWorker() {
      const entry =
        document.querySelector('script[type="module"][src]')?.getAttribute("src") ?? "./app.js";
      return new Worker(new URL("monaco.worker.js", new URL(entry, document.baseURI)).href, {
        name: "monaco-empty",
      });
    },
  };
}

export type EditorMode = "readonly" | "edit" | "diff";

interface Props {
  value: string;
  language: string;
  mode: EditorMode;
  original?: string;
  onChange?: (value: string) => void;
}

const LANGUAGE_ALIASES: Record<string, string> = {
  py: "python",
  python: "python",
  md: "markdown",
  markdown: "markdown",
  json: "json",
  js: "javascript",
  javascript: "javascript",
  sh: "shell",
  bash: "shell",
  log: "plaintext",
  text: "plaintext",
};

export function normalizeLanguage(language: string): string {
  return LANGUAGE_ALIASES[language.toLowerCase()] ?? "plaintext";
}

export function CodeEditor({ value, language, mode, original, onChange }: Props) {
  const host = useRef<HTMLDivElement | null>(null);
  const editor = useRef<StandaloneCodeEditor | null>(null);
  const diff = useRef<StandaloneDiffEditor | null>(null);
  const silent = useRef(false);
  const [failed, setFailed] = useState("");

  useEffect(() => {
    let cancelled = false;
    setFailed("");
    void loadMonaco().catch((cause: unknown) => {
      if (cancelled) return;
      setFailed(cause instanceof Error ? cause.message : String(cause));
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!host.current) return undefined;
    let disposed = false;
    let cleanup: (() => void) | undefined;

    void loadMonaco().then((monaco) => {
      if (disposed || !host.current) return;
      const model = monaco.editor.createModel(value, normalizeLanguage(language));
      const created = monaco.editor.create(host.current, {
        model,
        readOnly: mode === "readonly",
        automaticLayout: true,
        minimap: { enabled: false },
        fontSize: 12,
        lineHeight: 18,
        scrollBeyondLastLine: false,
        renderLineHighlight: "none",
        theme: "vs-dark",
        padding: { top: 8, bottom: 8 },
        wordWrap: "off",
      });
      editor.current = created;
      const subscription = model.onDidChangeContent(() => {
        if (silent.current) return;
        onChange?.(model.getValue());
      });
      cleanup = () => {
        subscription.dispose();
        created.dispose();
        model.dispose();
        editor.current = null;
      };
      if (disposed) cleanup();
    });
    return () => {
      disposed = true;
      cleanup?.();
    };
    // Recreate only when the file identity/language/mode changes; content is
    // pushed through the effect below so typing is not interrupted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [language, mode]);

  useEffect(() => {
    const model = editor.current?.getModel();
    if (!model) return;
    if (model.getValue() === value) return;
    silent.current = true;
    model.setValue(value);
    silent.current = false;
  }, [value]);

  useEffect(() => {
    if (!host.current) return undefined;
    if (mode !== "diff") {
      diff.current?.dispose();
      diff.current = null;
      host.current.classList.remove("code-diff");
      return undefined;
    }
    let disposed = false;
    let cleanup: (() => void) | undefined;
    host.current.classList.add("code-diff");
    const container = document.createElement("div");
    container.className = "code-diff-host";
    host.current.appendChild(container);

    void loadMonaco().then((monaco) => {
      if (disposed) return;
      const instance = monaco.editor.createDiffEditor(container, {
        readOnly: true,
        automaticLayout: true,
        renderSideBySide: true,
        minimap: { enabled: false },
        fontSize: 12,
        theme: "vs-dark",
      });
      diff.current = instance;
      instance.setModel({
        original: monaco.editor.createModel(original ?? "", normalizeLanguage(language)),
        modified: monaco.editor.createModel(value, normalizeLanguage(language)),
      });
      cleanup = () => {
        instance.dispose();
        diff.current = null;
      };
      if (disposed) cleanup();
    });
    return () => {
      disposed = true;
      cleanup?.();
      container.remove();
    };
  }, [mode, original, language, value]);

  return (
    <div className="code-editor" ref={host} data-testid="code-editor">
      {failed ? <p className="rf-read-note rf-read-error">{failed}</p> : null}
    </div>
  );
}
