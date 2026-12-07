import { createContext, useContext, useId, useRef, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

import { useT, tStatic } from "../../lib/i18n";
import { Icon } from "../../lib/icons";
import { IconButton } from "./Button";

interface FieldControlContextValue {
  describedBy?: string;
  invalid?: boolean;
}

const FieldContext = createContext<FieldControlContextValue>({});

export interface FieldProps {
  label?: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  required?: boolean;
  children: ReactNode;
  className?: string;
}

/**
 * Label + control + hint/error wrapper used across forms. The label wraps the
 * control (implicit association) and the hint/error text is linked to it through
 * `aria-describedby`, so screen readers read the reason a field is invalid.
 */
export function Field({ label, hint, error, required, children, className }: FieldProps) {
  const baseId = useId();
  const hintId = `${baseId}-hint`;
  const errorId = `${baseId}-error`;
  const describedBy = error ? errorId : hint ? hintId : undefined;

  return (
    <label className={["rf-field", className ?? ""].filter(Boolean).join(" ")}>
      {label ? (
        <span className="rf-field-label">
          {label}
          {required ? <span className="rf-req" aria-hidden="true">*</span> : null}
        </span>
      ) : null}
      <FieldContext.Provider value={{ describedBy, invalid: !!error }}>{children}</FieldContext.Provider>
      {error ? (
        <span className="rf-field-error" id={errorId} role="alert">
          {error}
        </span>
      ) : hint ? (
        <span className="rf-field-hint" id={hintId}>
          {hint}
        </span>
      ) : null}
    </label>
  );
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  icon?: Parameters<typeof Icon>[0]["name"];
  invalid?: boolean;
}

/** Text / number / password input with optional leading icon. */
export function Input({ icon, invalid, className, ...rest }: InputProps) {
  const field = useContext(FieldContext);
  const classes = ["rf-input", invalid || field.invalid ? "is-invalid" : "", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className="rf-input-wrap">
      {icon ? <span className="rf-input-icon"><Icon name={icon} size={15} /></span> : null}
      <input
        className={classes}
        aria-invalid={invalid || field.invalid || undefined}
        aria-describedby={field.describedBy}
        {...rest}
      />
    </span>
  );
}

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options?: SelectOption[];
}

export function Select({ options, className, children, ...rest }: SelectProps) {
  const field = useContext(FieldContext);
  const classes = ["rf-select", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className="rf-select-wrap">
      <select className={classes} aria-invalid={field.invalid || undefined} aria-describedby={field.describedBy} {...rest}>
        {options
          ? options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))
          : children}
      </select>
      <span className="rf-select-caret" aria-hidden="true"><Icon name="chevronDown" size={14} /></span>
    </span>
  );
}

export interface SearchBarProps {
  value: string;
  onChange: (value: string) => void;
  onSearch?: (value: string) => void;
  placeholder?: string;
  className?: string;
}

/** Search field with a leading magnifier and an optional search action. */
export function SearchBar({ value, onChange, onSearch, placeholder, className }: SearchBarProps) {
  const t = useT();
  const ph = placeholder ?? t("form.searchPlaceholder");
  return (
    <span className={["rf-search", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-search-icon"><Icon name="search" size={15} /></span>
      <input
        className="rf-search-input"
        type="search"
        aria-label={ph}
        value={value}
        placeholder={placeholder ?? t("form.searchPlaceholder")}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && onSearch) onSearch(value);
        }}
      />
      {value ? (
        <IconButton icon="close" size="sm" variant="plain" onClick={() => onChange("")} title={t("form.clear")} />
      ) : null}
    </span>
  );
}

export interface FileUploadProps {
  accept?: string;
  multiple?: boolean;
  onFiles: (files: File[]) => void;
  label?: ReactNode;
  hint?: ReactNode;
  className?: string;
}

/** Triggers a hidden file picker and reports the chosen files to the caller. */
export function FileUpload({ accept, multiple = false, onFiles, label, hint, className }: FileUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [names, setNames] = useState<string[]>([]);

  const handle = () => inputRef.current?.click();

  return (
    <span className={["rf-upload", className ?? ""].filter(Boolean).join(" ")}>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          if (files.length) {
            setNames(files.map((file) => file.name));
            onFiles(files);
          }
          event.target.value = "";
        }}
      />
      <button type="button" className="rf-upload-button" onClick={handle}>
        <Icon name="upload" size={15} />
        <span>{label ?? tStatic("form.chooseFile")}</span>
      </button>
      {hint ? <span className="rf-upload-hint">{hint}</span> : null}
      {names.length ? <span className="rf-upload-names">{names.join("、")}</span> : null}
    </span>
  );
}

export default Field;
