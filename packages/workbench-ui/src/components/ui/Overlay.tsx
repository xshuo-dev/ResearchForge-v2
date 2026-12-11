import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode, type RefObject } from "react";

import { Icon, type IconName } from "../../lib/icons";
import { useT } from "../../lib/i18n";
import { Button } from "./Button";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Focus contract for hand-rolled modal surfaces (preview, market) that predate
 * `Dialog`: move focus in, trap Tab, close on Escape, lock background scroll and
 * return focus to the trigger on unmount.
 */
export function useModalFocus(
  ref: RefObject<HTMLElement | null>,
  onClose: () => void,
  enabled = true,
): void {
  useEffect(() => {
    if (!enabled) return;
    const node = ref.current;
    const restore = (document.activeElement as HTMLElement | null) ?? null;
    const first = node?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? node)?.focus();

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !node) return;
      const items = Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
        (el) => el.offsetParent !== null || el === document.activeElement,
      );
      if (items.length === 0) {
        event.preventDefault();
        node.focus();
        return;
      }
      const firstEl = items[0];
      const lastEl = items[items.length - 1];
      if (event.shiftKey && (document.activeElement === firstEl || document.activeElement === node)) {
        event.preventDefault();
        lastEl.focus();
      } else if (!event.shiftKey && document.activeElement === lastEl) {
        event.preventDefault();
        firstEl.focus();
      }
    };

    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = previousOverflow;
      restore?.focus?.();
    };
  }, [ref, onClose, enabled]);
}

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  size?: "sm" | "md" | "lg";
  footer?: ReactNode;
  children: ReactNode;
  /** Set false while a destructive action is in flight so Escape cannot cancel it. */
  closeOnEscape?: boolean;
}

/**
 * Modal dialog with an overlay, header and optional footer.
 *
 * Handles the accessibility contract a modal needs: the title is wired to
 * `aria-labelledby`, focus moves into the dialog on open and is trapped while it
 * is open, background scrolling is locked, and focus returns to the trigger on
 * close.
 */
export function Dialog({ open, onClose, title, subtitle, size = "md", footer, children, closeOnEscape = true }: DialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const t = useT();

  // Shared focus contract: focus in, Tab trap, scroll lock, focus restore.
  useModalFocus(dialogRef, onClose, open && closeOnEscape);

  if (!open) return null;

  return (
    <div className="rf-dialog-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div
        className={`rf-dialog rf-dialog--${size}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        ref={dialogRef}
      >
        <header className="rf-dialog-head">
          <div>
            <h3 className="rf-dialog-title" id={titleId}>{title}</h3>
            {subtitle ? <p className="rf-dialog-sub">{subtitle}</p> : null}
          </div>
          <button type="button" className="rf-dialog-close" onClick={onClose} aria-label={t("ov.close")}>
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="rf-dialog-body">{children}</div>
        {footer ? <footer className="rf-dialog-foot">{footer}</footer> : null}
      </div>
    </div>
  );
}

export interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  message: ReactNode;
  confirmText?: string;
  cancelText?: string;
  tone?: "primary" | "danger";
  loading?: boolean;
}

/** Pre-built confirmation dialog for destructive or consequential actions. */
export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmText,
  cancelText,
  tone = "primary",
  loading = false,
}: ConfirmDialogProps) {
  const t = useT();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      closeOnEscape={!loading}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading}>
            {cancelText || t("ov.cancel")}
          </Button>
          <Button variant={tone === "danger" ? "danger" : "primary"} icon="check" onClick={onConfirm} loading={loading}>
            {confirmText || t("ov.confirm")}
          </Button>
        </>
      }
    >
      <p className="rf-confirm-message">{message}</p>
    </Dialog>
  );
}

export interface DropdownItem {
  id: string;
  label: ReactNode;
  icon?: IconName;
  danger?: boolean;
  disabled?: boolean;
  onSelect: () => void;
}

export interface DropdownProps {
  trigger: ReactNode;
  items: DropdownItem[];
  align?: "left" | "right";
  className?: string;
}

/** Small anchored menu that closes on outside click, Escape or selection. */
export function Dropdown({ trigger, items, align = "right", className }: DropdownProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  const close = (focusTrigger = false) => {
    setOpen(false);
    if (focusTrigger) triggerRef.current?.focus();
  };

  const focusItem = (index: number) => {
    const enabled = itemRefs.current.filter((el): el is HTMLButtonElement => !!el && !el.disabled);
    if (enabled.length === 0) return;
    enabled[(index + enabled.length) % enabled.length]?.focus();
  };

  const onMenuKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const enabled = itemRefs.current.filter((el): el is HTMLButtonElement => !!el && !el.disabled);
    const index = enabled.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      focusItem(index + 1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      focusItem(index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusItem(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusItem(enabled.length - 1);
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <div className={["rf-dropdown", className ?? ""].filter(Boolean).join(" ")} ref={ref}>
      <button
        ref={triggerRef}
        type="button"
        className="rf-dropdown-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setOpen(true);
            requestAnimationFrame(() => focusItem(0));
          }
        }}
      >
        {trigger}
      </button>
      {open ? (
        <div className={`rf-dropdown-menu rf-dropdown-menu--${align}`} role="menu" onKeyDown={onMenuKeyDown}>
          {items.map((item, index) => (
            <button
              key={item.id}
              ref={(el) => { itemRefs.current[index] = el; }}
              type="button"
              role="menuitem"
              className={["rf-dropdown-item", item.danger ? "is-danger" : "", item.disabled ? "is-disabled" : ""]
                .filter(Boolean)
                .join(" ")}
              disabled={item.disabled}
              onClick={() => {
                setOpen(false);
                item.onSelect();
              }}
            >
              {item.icon ? <Icon name={item.icon} size={15} /> : null}
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export interface TooltipProps {
  content: ReactNode;
  children: ReactNode;
  placement?: "top" | "bottom";
  className?: string;
}

/** CSS-driven tooltip shown on hover and keyboard focus. */
export function Tooltip({ content, children, placement = "top", className }: TooltipProps) {
  return (
    <span className={["rf-tooltip", `rf-tooltip--${placement}`, className ?? ""].filter(Boolean).join(" ")}>
      {children}
      <span className="rf-tooltip-bubble" role="tooltip">
        {content}
      </span>
    </span>
  );
}

export type ToastTone = "ok" | "warn" | "bad" | "info";

export interface ToastProps {
  tone?: ToastTone;
  title: string;
  message?: ReactNode;
  icon?: IconName;
  onClose?: () => void;
}

/** Inline toast used for non-blocking feedback. */
export function Toast({ tone = "info", title, message, icon, onClose }: ToastProps) {
  const t = useT();
  const iconName = icon ?? (tone === "ok" ? "check" : tone === "bad" ? "alert" : tone === "warn" ? "alert" : "info");
  return (
    <div
      className={`rf-toast rf-toast--${tone}`}
      // Errors interrupt; everything else waits its turn.
      role={tone === "bad" ? "alert" : "status"}
      aria-live={tone === "bad" ? "assertive" : "polite"}
      aria-atomic="true"
    >
      <span className="rf-toast-icon"><Icon name={iconName} size={16} /></span>
      <div className="rf-toast-body">
        <strong>{title}</strong>
        {message ? <span>{message}</span> : null}
      </div>
      {onClose ? (
        <button type="button" className="rf-toast-close" onClick={onClose} aria-label={t("ov.close")}>
          <Icon name="close" size={14} />
        </button>
      ) : null}
    </div>
  );
}

export default Dialog;
