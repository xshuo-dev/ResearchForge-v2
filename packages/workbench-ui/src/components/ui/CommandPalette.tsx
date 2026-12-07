import { useEffect, useMemo, useRef, useState } from "react";

import { NAV_GROUPS, type NavItem } from "../../lib/nav";
import { Icon, type IconName } from "../../lib/icons";
import { useT } from "../../lib/i18n";

export interface Command {
  id: string;
  label: string;
  hint?: string;
  icon?: IconName;
  group?: string;
  run: () => void;
}

interface Props {
  open: boolean;
  onClose: () => void;
  /** Extra commands appended after navigation commands. */
  commands?: Command[];
  /** Called when a navigation command is picked; the panel closes itself. */
  onNavigate: (path: string) => void;
}

/**
 * Global command palette (⌘K / Ctrl+K). Lists every workbench surface plus
 * caller-supplied quick actions, filtered by fuzzy subsequence match.
 */
export default function CommandPalette({ open, onClose, commands = [], onNavigate }: Props) {
  const t = useT();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const navCommands: Command[] = useMemo(
    () =>
      NAV_GROUPS.flatMap((group) =>
        group.items.map((item: NavItem) => ({
          id: `nav:${item.id}`,
          label: t(item.labelKey),
          hint: t(item.descKey),
          icon: item.icon,
          group: t(group.labelKey),
          run: () => onNavigate(item.path),
        })),
      ),
    [onNavigate],
  );

  const all = useMemo(() => [...navCommands, ...commands], [navCommands, commands]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return all.slice(0, 50);
    const scored: { cmd: Command; score: number }[] = [];
    for (const cmd of all) {
      const label = cmd.label.toLowerCase();
      const hint = (cmd.hint ?? "").toLowerCase();
      if (label.includes(q)) {
        scored.push({ cmd, score: label.indexOf(q) === 0 ? 0 : 1 });
      } else if (hint.includes(q)) {
        scored.push({ cmd, score: 2 });
      } else {
        // fuzzy subsequence over label
        let li = 0;
        let ok = true;
        for (const ch of q) {
          const idx = label.indexOf(ch, li);
          if (idx < 0) {
            ok = false;
            break;
          }
          li = idx + 1;
        }
        if (ok) scored.push({ cmd, score: 3 });
      }
    }
    return scored
      .sort((a, b) => a.score - b.score || a.cmd.label.localeCompare(b.cmd.label))
      .slice(0, 50)
      .map((s) => s.cmd);
  }, [all, query]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        setActive((current) => (filtered.length ? (current + 1) % filtered.length : 0));
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setActive((current) => (filtered.length ? (current - 1 + filtered.length) % filtered.length : 0));
      } else if (event.key === "Enter") {
        const picked = filtered[active];
        if (picked) {
          event.preventDefault();
          picked.run();
          onClose();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, filtered, active, onClose]);

  useEffect(() => {
    if (active < 0 || !listRef.current) return;
    const node = listRef.current.children[active] as HTMLElement | undefined;
    node?.scrollIntoView({ block: "nearest" });
  }, [active]);

  if (!open) return null;

  return (
    <div className="rf-cmdk rf-cmdk--open" role="dialog" aria-modal="true" aria-label={t("cp.title")}>
      <div className="rf-cmdk-backdrop" onClick={onClose} />
      <div className="rf-cmdk-panel" role="document">
        <div className="rf-cmdk-input-row">
          <Icon name="search" size={16} />
          <input
            ref={inputRef}
            className="rf-cmdk-input"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("cp.placeholder")}
            aria-label={t("cp.placeholder")}
            spellCheck={false}
          />
          <kbd className="rf-cmdk-esc">ESC</kbd>
        </div>
        <div className="rf-cmdk-hint" aria-hidden="true">
          <span><kbd>↑</kbd><kbd>↓</kbd> {t("cp.hintSelect")}</span>
          <span><kbd>↵</kbd> {t("cp.hintRun")}</span>
          <span><kbd>ESC</kbd> {t("cp.hintClose")}</span>
        </div>
        <div ref={listRef} className="rf-cmdk-list" role="listbox">
          {filtered.length === 0 ? (
            <div className="rf-cmdk-empty">
              <Icon name="search" size={18} />
              <p>{t("cp.noMatch")}</p>
            </div>
          ) : (
            filtered.map((cmd, index) => (
              <button
                key={cmd.id}
                className={["rf-cmdk-item", index === active ? "is-active" : ""]
                  .filter(Boolean)
                  .join(" ")}
                role="option"
                aria-selected={index === active}
                onMouseEnter={() => setActive(index)}
                onClick={() => {
                  cmd.run();
                  onClose();
                }}
              >
                <Icon name={cmd.icon ?? "search"} size={15} />
                <span className="rf-cmdk-label">{cmd.label}</span>
                {cmd.hint ? <span className="rf-cmdk-hint-text">{cmd.hint}</span> : null}
                {cmd.group ? <span className="rf-cmdk-group">{cmd.group}</span> : null}
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
