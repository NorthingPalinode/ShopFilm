import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { WorksCard } from "../components/WorksCard";
import { Button, Card, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";

export default function Works() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects, refetchInterval: (q) => q.state.data?.some((p) => p.status === "running") ? 2000 : false });
  const remove = useMutation({ mutationFn: api.deleteProject, onSuccess: () => client.invalidateQueries({ queryKey: ["projects"] }), onError: (error) => toast(errMsg(error)) });
  const reuse = useMutation({ mutationFn: api.reuseProject, onSuccess: ({ id }) => navigate(`/?reuse=${id}`), onError: (error) => toast(errMsg(error)) });
  return (
    <main className="app-width pb-18">
      <div className="page-head"><h1>我的作品</h1></div>
      {projects.data?.length ? <div className="grid gap-4 md:grid-cols-2">{projects.data.map((project) => (
        <WorksCard key={project.id} project={project} actions={
          <>
            <Button size="sm" variant="ghost" disabled={project.status === "running"} onClick={() => navigate(`/p/${project.id}?step=${project.step}`)}>继续精修</Button>
            <Button size="sm" variant="ghost" loading={reuse.isPending} onClick={() => reuse.mutate(project.id)}>换个商品再做一条</Button>
            <Button size="sm" variant="danger" loading={remove.isPending} disabled={project.status === "running"} onClick={() => { if (confirm(`删除「${project.title}」？`)) remove.mutate(project.id); }}>删除</Button>
          </>
        } />
      ))}</div> : <Card className="p-6 text-secondary">{projects.isPending ? "正在加载作品…" : projects.isError ? "作品加载失败" : <Link to="/" className="underline">还没有作品，去创作台拍一支</Link>}</Card>}
    </main>
  );
}
