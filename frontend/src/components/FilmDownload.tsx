import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useId } from "react";
import { api } from "../lib/api";
import { useProjectAction } from "../lib/hooks";
import type { ProjectState } from "../lib/types";
import { Button } from "./ui";

export function useFilmChecklist(data: ProjectState) {
  return useQuery({
    queryKey: ["checklist", data.project.id, data.project.updated_at, data.preview?.signature, data.end_card_seconds],
    queryFn: () => api.checklist(data.project.id),
  });
}

export function FilmDownload({ data, checked, checklist, fullWidth = false }: {
  data: ProjectState;
  checked: boolean;
  checklist: ReturnType<typeof useFilmChecklist>;
  fullWidth?: boolean;
}) {
  const job = data.export;
  const preview = data.preview;
  const reasonId = useId();
  const action = useProjectAction(data.project.id, () => api.export(data.project.id, { appearance: checked, facts_confirmed: checked }));
  const exporting = action.isPending || job?.status === "pending" || job?.status === "rendering";
  const previewReady = preview?.status === "succeeded" && !!preview.url && !data.preview_stale;
  const publishReady = !data.project.publish_stale;
  const download = previewReady && publishReady && job?.status === "succeeded" && !!job.url &&
    !!preview.signature && job.signature === preview.signature;
  const reason = !previewReady ? "请先更新成片预览" :
    !publishReady ? "请先更新发布文案" :
    !checked ? "先勾选核对，即可下载" :
    checklist.isError ? "核对清单加载失败，请重新检查" :
    !checklist.data ? "正在准备核对清单" :
    checklist.data.items.some((item) => item.blocking && !item.ok) ? "请先处理核对清单里的提示" : "";
  return (
    <div className={fullWidth ? "w-full" : ""}>
      {download ? (
        <a className={`inline-flex h-10 items-center justify-center gap-2 rounded-xl bg-coffee px-4 text-sm font-semibold text-on-coffee hover:bg-coffee-hover ${fullWidth ? "w-full" : ""}`} href={api.downloadUrl(job.id)}>
          <Download className="size-4" /> 下载成片
        </a>
      ) : (
        <>
          <Button
            className={`disabled:opacity-100 ${!exporting && reason ? "border border-border-warm !bg-subtle !text-secondary shadow-none" : ""} ${fullWidth ? "w-full" : ""}`}
            loading={exporting}
            disabled={!!reason}
            aria-describedby={!exporting && reason ? reasonId : undefined}
            icon={<Download className="size-4" />}
            onClick={() => action.mutate(undefined)}
          >
            {exporting ? "正在准备下载…" : job?.status === "failed" ? "重新导出成片" : "下载成片"}
          </Button>
          {!exporting && reason && <p id={reasonId} className="mt-1.5 text-xs text-secondary">{reason}</p>}
          {job?.status === "failed" && <p className="mt-2 text-sm text-danger">导出失败，请重试。</p>}
        </>
      )}
    </div>
  );
}
