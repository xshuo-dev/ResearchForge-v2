import { useEffect, useRef, useState, type ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";
import { Button } from "./Button";

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  size?: "sm" | "md" | "lg";
  footer?: ReactNode;
  children: ReactNode;
}

/** Modal dialog with an overlay, header and optional footer. */
export function Dialog({ open, onClose, title, subtitle, size = "md", footer, children }: DialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="rf-dialog-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div className={`rf-dialog rf-dialog--${size}`} role="dialog" aria-modal="true">
        <header className="rf-dialog-head">
          <div>
            <h3 className="rf-dialog-title">{title}</h3>
            {subtitle ? <p className="rf-dialog-sub">{subtitle}</p> : null}
          </div>
          <button type="button" className="rf-dialog-close" onClick={onClose} aria-label="关闭">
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
  confirmText = "确认",
  cancelText = "取消",
  tone = "primary",
  loading = false,
}: ConfirmDialogProps) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading}>
            {cancelText}
          </Button>
          <Button variant={tone === "danger" ? "danger" : "primary"} icon="check" onClick={onConfirm} loading={loading}>
            {confirmText}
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

/** Small anchored menu that closes on outside click or selection. */
export function Dropdown({ trigger, items, align = "right", className }: DropdownProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  return (
    <div className={["rf-dropdown", className ?? ""].filter(Boolean).join(" ")} ref={ref}>
      <span className="rf-dropdown-trigger" onClick={() => setOpen((value) => !value)}>
        {trigger}
      </span>
      {open ? (
        <div className={`rf-dropdown-menu rf-dropdown-menu--${align}`}>
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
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
  const iconName = icon ?? (tone === "ok" ? "check" : tone === "bad" ? "alert" : tone === "warn" ? "alert" : "info");
  return (
    <div className={`rf-toast rf-toast--${tone}`} role="status">
      <span className="rf-toast-icon"><Icon name={iconName} size={16} /></span>
      <div className="rf-toast-body">
        <strong>{title}</strong>
        {message ? <span>{message}</span> : null}
      </div>
      {onClose ? (
        <button type="button" className="rf-toast-close" onClick={onClose} aria-label="关闭">
          <Icon name="close" size={14} />
        </button>
      ) : null}
    </div>
  );
}

export default Dialog;
