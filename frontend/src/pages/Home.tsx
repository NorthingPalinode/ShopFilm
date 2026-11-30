import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, ChevronRight, Clapperboard, Film, Layers, ListChecks, Search, Store, Sun, Zap } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { HomeShowcase } from "../components/HomeShowcase";
import { TemplatePreviewDialog } from "../components/TemplatePreview";
import { Button, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { GOALS, goalLabel, projectUrl, STEPS, templateCover, templateCreateUrl } from "../lib/production";
import type { FilmTemplate, ProjectSummary } from "../lib/types";
import "./Home.css";

const ENTRY_LINKS = [
  { to: "/create", label: "一句话出片", detail: "照片加一句宣传需求", icon: Zap },
  { to: "/create?mode=quick", label: "快速出片", detail: "按表单填写商品与活动", icon: ListChecks },
  { to: "/create?mode=director", label: "导演模式", detail: "逐镜调整画面与声音", icon: Clapperboard },
  { to: "/library", label: "素材模板库", detail: "模板、运镜和配乐", icon: Layers },
];

const FEATURED_TEMPLATES = ["new-light", "half-price", "bakery", "espresso-craft", "opening"];
const PROJECT_DATE = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

export default function Home() {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  if (params.has("template") || params.has("reuse")) return <Navigate replace to={{ pathname: "/create", search }} />;
  return <HomeDashboard />;
}

function HomeDashboard() {
  const navigate = useNavigate();
  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });
  const shop = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  const [filter, setFilter] = useState("");
  const [activeTemplate, setActiveTemplate] = useState<FilmTemplate | null>(null);
  const [about, setAbout] = useState(false);

  const shopName = shop.data?.name.trim();
  const recent = projects.data?.slice(0, 4) ?? [];
  const builtins = (templates.data ?? []).filter((item) => !item.mine);
  const featured = FEATURED_TEMPLATES.flatMap((id) => builtins.find((item) => item.id === id) ?? []);
  const visible = (filter
    ? builtins.filter((item) => item.goal === filter)
    : [...featured, ...builtins.filter((item) => !FEATURED_TEMPLATES.includes(item.id))]
  ).slice(0, 5);

  return (
    <main className="app-width home-dashboard">
      <header className="dashboard-top">
        <div className="dashboard-greeting">
          <Sun aria-hidden="true" />
          <p>{shopName ? `${shopName}，欢迎回来` : "小店主理人，欢迎回来"}</p>
        </div>
        <DashboardSearch
          templates={templates.data ?? []}
          projects={projects.data ?? []}
          pending={templates.isPending || projects.isPending}
          hasError={templates.isError || projects.isError}
        />
        <Link to="/shop" className="dashboard-shop" title={shopName || "店铺资料"}>
          <span className="dashboard-shop-avatar">
            {shop.data?.logo_url ? <img src={shop.data.logo_url} alt="" /> : <Store aria-hidden="true" />}
          </span>
          <span className="truncate">{shopName || "店铺资料"}</span>
          <ChevronRight aria-hidden="true" />
        </Link>
      </header>

      <HomeShowcase />

      <nav aria-label="创作与素材入口" className="dashboard-shortcuts">
        {ENTRY_LINKS.map(({ to, label, detail, icon: Icon }) => (
          <Link to={to} key={to} className="dashboard-shortcut">
            <span className="dashboard-shortcut-icon"><Icon aria-hidden="true" /></span>
            <span><strong>{label}</strong><small>{detail}</small></span>
            <ChevronRight className="dashboard-shortcut-arrow" aria-hidden="true" />
          </Link>
        ))}
      </nav>

      <section className="dashboard-section" aria-labelledby="dashboard-works">
        <div className="dashboard-section-head">
          <h2 id="dashboard-works"><Clapperboard aria-hidden="true" />最近作品</h2>
          <Link to="/works" className="dashboard-more">全部作品 <ChevronRight aria-hidden="true" /></Link>
        </div>
        {recent.length > 0 ? (
          <ul className="dashboard-projects">
            {recent.map((project) => <li key={project.id}><RecentProjectCard project={project} /></li>)}
          </ul>
        ) : (
          <div className="studio-message">
            {projects.isPending ? <p role="status"><Spinner /> 正在加载作品…</p>
              : projects.isError ? <><p>作品加载失败。</p><Button size="sm" variant="outline" onClick={() => void projects.refetch()}>重试</Button></>
              : <><p>拍好的短片和创作草稿会出现在这里。</p><Link to="/create" className="dashboard-more">创建第一支视频 <ChevronRight aria-hidden="true" /></Link></>}
          </div>
        )}
      </section>

      <section className="dashboard-section" aria-labelledby="dashboard-templates">
        <div className="dashboard-section-head dashboard-template-head">
          <h2 id="dashboard-templates"><Layers aria-hidden="true" />推荐模板</h2>
          <div className="dashboard-filters" role="group" aria-label="筛选推荐模板">
            <button type="button" aria-pressed={!filter} onClick={() => setFilter("")}>推荐</button>
            {GOALS.map(([id, label]) => (
              <button type="button" key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>
            ))}
          </div>
          <Link to="/library" className="dashboard-more">更多模板 <ChevronRight aria-hidden="true" /></Link>
        </div>
        {templates.isPending && <p className="studio-message" role="status"><Spinner /> 正在加载模板…</p>}
        {templates.isError && <div className="studio-message"><p>模板加载失败。</p><Button size="sm" variant="outline" onClick={() => void templates.refetch()}>重试</Button></div>}
        {templates.isSuccess && (visible.length ? (
          <ul className="dashboard-templates">
            {visible.map((item) => {
              const cover = templateCover(item, "16:9");
              return (
              <li key={item.id}>
                <button type="button" className="dashboard-template" onClick={() => setActiveTemplate(item)}>
                  <span className="dashboard-template-cover">
                    {cover ? <img src={cover} alt="" loading="lazy" /> : <Film className="size-7 text-muted" aria-hidden="true" />}
                    <span className="dashboard-media-meta"><Film aria-hidden="true" />{item.shot_count} 镜 · {item.duration} 秒</span>
                  </span>
                  <span className="dashboard-template-copy">
                    <strong>{item.title}</strong>
                    <span className="dashboard-template-open"><ArrowUpRight aria-hidden="true" /></span>
                  </span>
                </button>
              </li>
              );
            })}
          </ul>
        ) : <p className="studio-message" role="status">这个场景暂时没有模板。</p>)}
      </section>

      <button type="button" className="dashboard-credits" onClick={() => setAbout(true)}>模型与音乐署名</button>
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      {activeTemplate && <TemplatePreviewDialog template={activeTemplate} onDismiss={() => setActiveTemplate(null)} onUse={(item, ratio) => navigate(templateCreateUrl(item, ratio))} />}
    </main>
  );
}

function RecentProjectCard({ project }: { project: ProjectSummary }) {
  const timestamp = project.updated_at ? new Date(project.updated_at) : null;
  const updated = timestamp && Number.isFinite(timestamp.getTime()) ? PROJECT_DATE.format(timestamp) : null;
  const status = project.status === "done"
    ? "已完成"
    : project.status === "running"
      ? `拍摄中 · ${project.progress}%`
      : STEPS[project.step - 1] || "草稿";
  return (
    <Link to={projectUrl(project)} className="dashboard-project" title={project.title}>
      <span className="dashboard-project-cover">
        {project.thumb ? <img src={project.thumb} alt="" loading="lazy" /> : <Film aria-hidden="true" />}
        {project.status === "done" && project.duration > 0 && <span className="dashboard-media-meta">{Math.round(project.duration)} 秒</span>}
      </span>
      <span className="dashboard-project-copy">
        <strong>{project.title}</strong>
        <span className="dashboard-project-status" data-status={project.status}>{status}</span>
        {updated && <time dateTime={project.updated_at ?? undefined}>{updated}</time>}
      </span>
    </Link>
  );
}

function DashboardSearch({ templates, projects, pending, hasError }: {
  templates: FilmTemplate[];
  projects: ProjectSummary[];
  pending: boolean;
  hasError: boolean;
}) {
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const term = search.trim().toLowerCase();
  const results = term ? [
    ...templates.filter((item) => `${item.title} ${item.category} ${goalLabel(item.goal)}`.toLowerCase().includes(term)).slice(0, 4)
      .map((item) => ({ label: item.title, type: "模板", to: `/templates/${encodeURIComponent(item.id)}` })),
    ...projects.filter((item) => `${item.title} ${item.category}`.toLowerCase().includes(term)).slice(0, 4)
      .map((item) => ({ label: item.title, type: "作品", to: projectUrl(item) })),
  ] : [];

  return (
    <div className="dashboard-search" role="search" aria-label="搜索模板和作品"
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open || !term) return;
        event.preventDefault();
        event.currentTarget.querySelector("input")?.focus();
        setOpen(false);
      }}>
      <Search aria-hidden="true" />
      <input type="search" value={search} aria-label="搜索模板或作品" placeholder="搜索模板或作品"
        onFocus={() => setOpen(true)} onChange={(event) => { setSearch(event.target.value); setOpen(true); }} />
      {open && term && <div className="dashboard-search-results">
        <p role="status" className={results.length ? "sr-only" : undefined}>
          {results.length ? `找到 ${results.length} 条结果` : pending ? "正在加载搜索数据…" : hasError ? "部分搜索数据加载失败" : "没有找到匹配的模板或作品"}
        </p>
        {results.length > 0 && <ul>{results.map((result) => <li key={result.to}>
          <Link to={result.to} title={result.label}><span className="truncate">{result.label}</span><small>{result.type}</small></Link>
        </li>)}</ul>}
      </div>}
    </div>
  );
}
