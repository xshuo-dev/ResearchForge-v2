import type { ButtonHTMLAttributes, ReactNode } from "react";

import { Icon, type IconName } from "../../lib/icons";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "subtle";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: IconName;
  iconRight?: IconName;
  loading?: boolean;
  block?: boolean;
  children?: ReactNode;
}

/** Enterprise button: primary action, secondary, ghost, danger and subtle. */
export function Button({
  variant = "secondary",
  size = "md",
  icon,
  iconRight,
  loading = false,
  block = false,
  className,
  children,
  disabled,
  ...rest
}: ButtonProps) {
  const classes = [
    "rf-btn",
    `rf-btn--${variant}`,
    `rf-btn--${size}`,
    block ? "rf-btn--block" : "",
    loading ? "is-loading" : "",
    className ?? "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button type="button" className={classes} disabled={disabled || loading} {...rest}>
      {loading ? (
        <span className="rf-spinner" aria-hidden="true" />
      ) : icon ? (
        <Icon name={icon} size={size === "sm" ? 14 : 15} />
      ) : null}
      {children ? <span className="rf-btn-label">{children}</span> : null}
      {iconRight ? <Icon name={iconRight} size={size === "sm" ? 14 : 15} /> : null}
    </button>
  );
}

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName;
  size?: ButtonSize;
  variant?: "plain" | "ghost" | "primary";
  title?: string;
}

/** Square, icon-only button used in toolbars, cards and headers. */
export function IconButton({
  icon,
  size = "md",
  variant = "plain",
  className,
  title,
  ...rest
}: IconButtonProps) {
  const classes = [
    "rf-icon-btn",
    `rf-icon-btn--${size}`,
    `rf-icon-btn--${variant}`,
    className ?? "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <button type="button" className={classes} title={title} aria-label={title} {...rest}>
      <Icon name={icon} size={size === "sm" ? 14 : 16} />
    </button>
  );
}

export default Button;
