import { useCallback } from "react";

import { getLocale, translate, useLocale, type Locale } from "./i18n";

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 100 || unit === 0 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
}

export function formatTime(ms: number | null | undefined): string {
  if (!ms) return "—";
  const date = new Date(ms);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function formatClock(ts: string): string {
  if (!ts) return "—";
  const match = ts.match(/T(\d{2}:\d{2}:\d{2})/);
  return match ? match[1] : ts;
}

export function relativeTime(ms: number, locale: Locale = getLocale()): string {
  const delta = Date.now() - ms;
  if (delta < 60_000) return translate(locale, "time.justNow");
  if (delta < 3_600_000) return translate(locale, "time.minutesAgo", { n: Math.floor(delta / 60_000) });
  if (delta < 86_400_000) return translate(locale, "time.hoursAgo", { n: Math.floor(delta / 3_600_000) });
  return translate(locale, "time.daysAgo", { n: Math.floor(delta / 86_400_000) });
}

/** Canonical key table: the visible label lives in the dictionary (`state.*`). */
export const STATE_LABEL: Record<string, string> = {
  completed: "state.completed",
  failed: "state.failed",
  cancelled: "state.cancelled",
  failed_cancellation: "state.failed_cancellation",
  paused: "state.paused",
  running: "state.running",
  unknown: "state.unknown",
};

export function stateLabel(state: string, locale: Locale = getLocale()): string {
  const key = STATE_LABEL[state];
  if (!key) return state;
  return translate(locale, key);
}

/** Reactive view of stateLabel(): re-renders when the locale changes. */
export function useStateLabel(): (state: string) => string {
  const locale = useLocale();
  return useCallback((state: string) => stateLabel(state, locale), [locale]);
}

/** Reactive view of relativeTime(): re-renders when the locale changes. */
export function useRelativeTime(): (ms: number) => string {
  const locale = useLocale();
  return useCallback((ms: number) => relativeTime(ms, locale), [locale]);
}

export function stateTone(state: string): string {
  switch (state) {
    case "completed":
      return "ok";
    case "failed":
    case "failed_cancellation":
      return "bad";
    case "cancelled":
    case "paused":
      return "warn";
    case "running":
      return "info";
    default:
      return "mute";
  }
}

export const EVENT_TONE: Record<string, string> = {
  "task.created": "mute",
  "task.started": "info",
  "task.input": "accent",
  "agent.message": "accent",
  "tool.started": "info",
  "tool.finished": "ok",
  "tool.error": "bad",
  "artifact.created": "ok",
  "approval.requested": "warn",
  "approval.granted": "ok",
  "approval.denied": "bad",
  "task.paused": "warn",
  "task.interrupted": "warn",
  "task.completed": "ok",
  "task.failed": "bad",
  "task.cancelled": "warn",
  "token.usage": "mute",
  "runtime.log": "mute",
};

export function eventTone(type: string): string {
  return EVENT_TONE[type] ?? "mute";
}

export function payloadText(payload: Record<string, unknown>, key: string): string {
  const value = payload?.[key];
  if (typeof value === "string") return value;
  if (value == null) return "";
  return JSON.stringify(value);
}
