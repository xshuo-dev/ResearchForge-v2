import { useCallback, useEffect, useRef, useState } from "react";

export interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

export interface UseAsyncResult<T> extends AsyncState<T> {
  reload: () => void;
  setData: (value: T | null) => void;
}

/**
 * Minimal, dependency-free data-fetching hook.
 *
 * Runs `fetcher` on mount and whenever `deps` change, exposes loading/error
 * state and a reload hook. Remounts are guarded so a page that navigates away
 * mid-flight never writes into an unmounted tree.
 */
export function useAsync<T>(
  fetcher: () => Promise<T>,
  deps: unknown[] = [],
): UseAsyncResult<T> {
  const [state, setState] = useState<AsyncState<T>>({ data: null, loading: true, error: null });
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const run = useCallback(() => {
    let cancelled = false;
    setState((prev) => ({ ...prev, loading: true, error: null }));
    void fetcherRef
      .current()
      .then((data) => {
        if (!cancelled) setState({ data, loading: false, error: null });
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        const message = cause instanceof Error ? cause.message : String(cause);
        setState({ data: null, loading: false, error: message });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => run(), [run, ...deps]);

  const reload = useCallback(() => {
    void run();
  }, [run]);

  const setData = useCallback((value: T | null) => {
    setState((prev) => ({ ...prev, data: value }));
  }, []);

  return { ...state, reload, setData };
}
