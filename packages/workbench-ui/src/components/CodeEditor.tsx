import { useEffect, useRef } from "react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
// One bundle registers every basic language (python, markdown, shell, json, ...).
import "monaco-editor/esm/vs/basic-languages/monaco.contribution";

/**
 * Monaco wrapper.
 *
 * The workbench talks to Monaco directly, never to a filesystem: `value` is the
 * only content it shows and `onChange` is the only way text leaves the editor.
 * Diff mode compares the buffer against `original`, which the host supplies from
 * the file it actually read - nothing is inferred here.
 */

// No language service worker is bundled: Python/Markdown/Shell tokenisation is
// main-thread, so a inert worker keeps Monaco happy without shipping 4 MB of
// TypeScript workers we would never use.
(globalThis as unknown as { MonacoEnvironment?: unknown }).MonacoEnvironment = {
  getWorker() {
    const blob = new Blob(["self.onmessage = function () {};"], { type: "text/javascript" });
    return new Worker(URL.createObjectURL(blob));
  },
};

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
  const editor = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const diff = useRef<monaco.editor.IStandaloneDiffEditor | null>(null);
  const silent = useRef(false);

  useEffect(() => {
    if (!host.current) return undefined;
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
    return () => {
      subscription.dispose();
      created.dispose();
      model.dispose();
      editor.current = null;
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
    host.current.classList.add("code-diff");
    const container = document.createElement("div");
    container.className = "code-diff-host";
    host.current.appendChild(container);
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
    return () => {
      instance.dispose();
      container.remove();
      diff.current = null;
    };
  }, [mode, original, language, value]);

  return <div className="code-editor" ref={host} data-testid="code-editor" />;
}
