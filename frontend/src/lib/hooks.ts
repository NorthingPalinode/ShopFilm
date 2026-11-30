import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { ProjectState } from "./types";
import { errMsg, toast } from "../components/ui";

export function isBusy(d?: ProjectState) {
  if (!d) return false;
  return (
    d.stats.running > 0 ||
    d.shots.some((shot) => shot.video_versions.some((task) => task.qc_status === "running")) ||
    !!d.project.autopilot?.running ||
    d.preview?.status === "pending" ||
    d.preview?.status === "rendering" ||
    d.export?.status === "pending" ||
    d.export?.status === "rendering"
  );
}

export function useFinishedPreview(data?: ProjectState) {
  const latest = data?.preview;
  const id = data?.project.id ?? "";
  const [seen, setSeen] = useState<{ id: string; preview: NonNullable<ProjectState["preview"]> }>();
  const current = latest?.status === "succeeded" && latest.url ? latest : undefined;
  useEffect(() => {
    if (current) setSeen({ id, preview: current });
  }, [id, current]);
  const query = useQuery({
    queryKey: ["finished-preview", id, latest?.id, latest?.status === "succeeded"],
    queryFn: () => api.finishedPreview(id),
    enabled: !!latest,
    placeholderData: (previous, query) => query?.queryKey[1] === id ? previous : undefined,
  });
  const preview = current ?? query.data?.preview ?? (seen?.id === id ? seen.preview : undefined);
  return {
    preview,
    saved: query.data?.preview.id === preview?.id ? query.data ?? undefined : undefined,
    isPending: query.isPending,
  };
}

export function useProject(id: string) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => api.getProject(id),
    refetchInterval: (q) => (isBusy(q.state.data) ? 1500 : false),
  });
}

/** Mutation that refreshes the project afterwards; if it returns a ProjectState it is applied directly. */
export function useProjectAction<A>(id: string, fn: (arg: A) => Promise<unknown>, opts?: { success?: string }) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (data) => {
      if (data && typeof data === "object" && "project" in (data as object)) {
        qc.setQueryData(["project", id], data);
      } else {
        await qc.invalidateQueries({ queryKey: ["project", id] });
      }
      if (opts?.success) toast(opts.success, "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
}

/** Debounced callback that survives re-renders. */
export function useDebounced<T extends unknown[]>(fn: (...args: T) => void, ms: number, flushOnUnmount = false) {
  const fnRef = useRef(fn);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef<T | null>(null);
  useEffect(() => {
    fnRef.current = fn;
  }, [fn]);
  const cancel = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
    pending.current = null;
  }, []);
  const flush = useCallback(() => {
    const args = pending.current;
    cancel();
    if (args) fnRef.current(...args);
  }, [cancel]);
  useEffect(() => () => {
    if (flushOnUnmount) flush();
    else cancel();
  }, [cancel, flush, flushOnUnmount]);
  const schedule = useCallback((...args: T) => {
    cancel();
    pending.current = args;
    timer.current = setTimeout(flush, ms);
  }, [cancel, flush, ms]);
  return { schedule, cancel, flush };
}

export const fmtSec = (s: number | null | undefined) => (s == null ? "—" : s < 60 ? `${s.toFixed(0)} 秒` : `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒`);
