import { useRef, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

import { Icon } from "../../lib/icons";
import { IconButton } from "./Button";

export interface FieldProps {
  label?: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  required?: boolean;
  children: ReactNode;
  className?: string;
}

/** Label + control + hint/error wrapper used across forms. */
export function Field({ label, hint, error, required, children, className }: FieldProps) {
  return (
    <label className={["rf-field", className ?? ""].filter(Boolean).join(" ")}>
      {label ? (
        <span className="rf-field-label">
          {label}
          {required ? <span className="rf-req">*</span> : null}
        </span>
      ) : null}
      {children}
      {error ? <span className="rf-field-error">{error}</span> : hint ? <span className="rf-field-hint">{hint}</span> : null}
    </label>
  );
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  icon?: Parameters<typeof Icon>[0]["name"];
  invalid?: boolean;
}

/** Text / number / password input with optional leading icon. */
export function Input({ icon, invalid, className, ...rest }: InputProps) {
  const classes = ["rf-input", invalid ? "is-invalid" : "", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className="rf-input-wrap">
      {icon ? <span className="rf-input-icon"><Icon name={icon} size={15} /></span> : null}
      <input className={classes} {...rest} />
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
  const classes = ["rf-select", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className="rf-select-wrap">
      <select className={classes} {...rest}>
        {options
          ? options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))
          : children}
      </select>
      <span className="rf-select-caret"><Icon name="chevronDown" size={14} /></span>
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
export function SearchBar({ value, onChange, onSearch, placeholder = "搜索…", className }: SearchBarProps) {
  return (
    <span className={["rf-search", className ?? ""].filter(Boolean).join(" ")}>
      <span className="rf-search-icon"><Icon name="search" size={15} /></span>
      <input
        className="rf-search-input"
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && onSearch) onSearch(value);
        }}
      />
      {value ? (
        <IconButton icon="close" size="sm" variant="plain" onClick={() => onChange("")} title="清除" />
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
        <span>{label ?? "选择文件"}</span>
      </button>
      {hint ? <span className="rf-upload-hint">{hint}</span> : null}
      {names.length ? <span className="rf-upload-names">{names.join("、")}</span> : null}
    </span>
  );
}

export default Field;
