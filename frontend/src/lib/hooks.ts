import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "./api";
import type { ProjectState } from "./types";
import { errMsg, toast } from "../components/ui";

export function isBusy(d?: ProjectState) {
  if (!d) return false;
  return (
    d.stats.running > 0 ||
    !!d.project.autopilot?.running ||
    d.preview?.status === "pending" ||
    d.preview?.status === "rendering" ||
    d.export?.status === "pending" ||
    d.export?.status === "rendering"
  );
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
    onSuccess: (data) => {
      if (data && typeof data === "object" && "project" in (data as object)) {
        qc.setQueryData(["project", id], data);
      } else {
        qc.invalidateQueries({ queryKey: ["project", id] });
      }
      if (opts?.success) toast(opts.success, "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
}

/** Debounced callback that survives re-renders. */
export function useDebounced<T extends unknown[]>(fn: (...args: T) => void, ms: number) {
  const fnRef = useRef(fn);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    fnRef.current = fn;
  }, [fn]);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);
  return (...args: T) => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => fnRef.current(...args), ms);
  };
}

export const fmtSec = (s: number | null | undefined) => (s == null ? "—" : s < 60 ? `${s.toFixed(0)} 秒` : `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒`);
