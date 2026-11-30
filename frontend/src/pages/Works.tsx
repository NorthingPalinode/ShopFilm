import { useMutation, useMutationState, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { WorksCard } from "../components/WorksCard";
import { Button, Spinner, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";

const FILTERS = [["all", "全部"], ["draft", "草稿"], ["running", "进行中"], ["done", "已完成"]] as const;

export default function Works() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("all");
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });
  const remove = useMutation({ mutationKey: ["works-delete"], mutationFn: api.deleteProject, onSuccess: () => client.invalidateQueries({ queryKey: ["projects"] }), onError: (error) => toast(errMsg(error)) });
  const reuse = useMutation({ mutationKey: ["works-reuse"], mutationFn: api.reuseProject, onSuccess: ({ id }) => navigate(`/?reuse=${id}`), onError: (error) => toast(errMsg(error)) });
  const removing = useMutationState({ filters: { mutationKey: ["works-delete"], status: "pending" }, select: (mutation) => mutation.state.variables });
  const reusing = useMutationState({ filters: { mutationKey: ["works-reuse"], status: "pending" }, select: (mutation) => mutation.state.variables });
  const visible = projects.data?.filter((project) => filter === "all" || project.status === filter) ?? [];
  return (
    <main className="app-width pb-18">
      <div className="page-head"><h1>我的作品</h1></div>
      <div className="section-head border-t border-border-warm pt-3">
        <div className="flex flex-wrap gap-1" aria-label="作品状态">
          {FILTERS.map(([id, label]) => <button key={id} className="goal-chip" aria-pressed={id === filter} onClick={() => setFilter(id)}>{label}</button>)}
        </div>
        <Link className="studio-primary-link" to="/"><Plus className="size-4" /> 新短片</Link>
      </div>
      {visible.length ? <div className="grid gap-3 md:grid-cols-2">{visible.map((project) => (
        <WorksCard key={project.id} project={project} actions={
          <>
            <Button size="sm" variant="ghost" disabled={project.status === "running"} onClick={() => navigate(`/p/${project.id}?step=${project.step}`)}>继续精修</Button>
            <Button size="sm" variant="ghost" loading={reusing.includes(project.id)} disabled={removing.includes(project.id)} onClick={() => reuse.mutate(project.id)}>换个商品再做一条</Button>
            <Button size="sm" variant="danger" loading={removing.includes(project.id)} disabled={project.status === "running" || reusing.includes(project.id)} onClick={() => { if (confirm(`删除「${project.title}」？`)) remove.mutate(project.id); }}>删除</Button>
          </>
        } />
      ))}</div> : <div className="studio-message">
        {projects.isPending ? <p className="flex items-center gap-2" role="status"><Spinner /> 正在加载作品…</p>
          : projects.isError ? <><p>作品加载失败</p><Button size="sm" variant="outline" onClick={() => void projects.refetch()}>重试</Button></>
          : filter === "all" ? <Link to="/" className="underline">还没有作品，去创作台拍一支</Link>
          : <p>暂无{FILTERS.find(([id]) => id === filter)?.[1]}作品。</p>}
      </div>}
    </main>
  );
}
