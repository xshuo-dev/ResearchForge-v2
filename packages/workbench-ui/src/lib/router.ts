import { useCallback, useEffect, useState } from "react";

/** Read the current hash route, always normalised to a leading `/`. */
export function readHash(): string {
  if (typeof window === "undefined") return "/";
  const raw = window.location.hash.replace(/^#/, "").trim();
  if (!raw) return "/";
  return raw.startsWith("/") ? raw : `/${raw}`;
}

/** Programmatic navigation through the hash. */
export function navigate(path: string): void {
  if (typeof window === "undefined") return;
  const clean = path.startsWith("/") ? path : `/${path}`;
  if (readHash() === clean) return;
  window.location.hash = clean;
}

/** Subscribe to hash changes; returns an unsubscribe hook. */
export function subscribeRoute(onRoute: (path: string) => void): () => void {
  const handler = () => onRoute(readHash());
  window.addEventListener("hashchange", handler);
  return () => window.removeEventListener("hashchange", handler);
}

/** React hook exposing the live route and a navigate function. */
export function useRoute(): [string, (path: string) => void] {
  const [path, setPath] = useState<string>(() => readHash());
  useEffect(() => subscribeRoute(setPath), []);
  const go = useCallback((next: string) => navigate(next), []);
  return [path, go];
}

/** Split a route into its non-empty segments. */
export function splitPath(path: string): string[] {
  return path.split("/").filter(Boolean);
}

/** Read a query parameter from the hash route, or null when absent. */
export function readQueryParam(name: string): string | null {
  if (typeof window === "undefined") return null;
  const raw = window.location.hash.replace(/^#/, "");
  const queryIndex = raw.indexOf("?");
  if (queryIndex < 0) return null;
  const params = new URLSearchParams(raw.slice(queryIndex + 1));
  const value = params.get(name);
  return value && value.trim() ? value : null;
}

/**
 * Seed local page state from a route query parameter (e.g. `?project=abc`).
 * Pages call this once on mount so a hand-off from another page can preselect
 * the project without a second picker.
 */
export function useQueryParam(name: string): string {
  const [value, setValue] = useState<string>(() => readQueryParam(name) ?? "");
  useEffect(() => {
    const off = subscribeRoute(() => {
      const next = readQueryParam(name) ?? "";
      setValue((current) => (current === next ? current : next));
    });
    return off;
  }, [name]);
  return value;
}

/**
 * Write a query parameter into the hash without adding a history entry and
 * without firing a route change (the page stays mounted, its state is kept).
 * This keeps the visible URL shareable and stable across a reload.
 */
export function setQueryParam(name: string, value: string): void {
  if (typeof window === "undefined") return;
  const raw = window.location.hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  const params = new URLSearchParams(query);
  const current = params.get(name) ?? "";
  if (current === value) return;
  if (value) params.set(name, value);
  else params.delete(name);
  const next = params.toString() ? `${path}?${params.toString()}` : path;
  window.history.replaceState(null, "", `#${next}`);
}
