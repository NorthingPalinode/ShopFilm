import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Film, Layers, LayoutGrid, SlidersHorizontal, Store } from "lucide-react";
import { Suspense, useEffect, useState, type CSSProperties } from "react";
import { Link, matchPath, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { projectUrl, STEPS } from "../lib/production";
import { Brand } from "./Brand";
import { ModelSettingsModal } from "./ModelSettingsModal";
import { Spinner } from "./ui";

const NAV_ITEMS = [
  { to: "/", label: "创作台", icon: LayoutGrid, paths: ["/"] },
  { to: "/library", label: "素材模板库", icon: Layers, paths: ["/library", "/templates/:id"] },
  { to: "/works", label: "我的作品", icon: Film, paths: ["/works", "/p/:id", "/film/:id"] },
  { to: "/shop", label: "店铺资料", icon: Store, paths: ["/shop"] },
];

export default function AppShell() {
  const { pathname } = useLocation();
  const activeNav = NAV_ITEMS.findIndex(({ paths }) => paths.some((path) => matchPath(path, pathname)));
  const [modelsOpen, setModelsOpen] = useState(false);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  const models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const shop = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.listProjects,
    refetchInterval: (query) => query.state.data?.some((project) => project.status === "running") ? 2000 : false,
  });
  const totalWorks = projects.data?.length ?? 0;
  const recent = projects.data?.slice(0, 3) ?? [];
  const registry = models.data;
  const currentVideo = registry?.slots.video.find((profile) => profile.id === registry.active.video);
  const mock = import.meta.env.DEV && registry && (["llm", "image", "video"] as const).some(
    (slot) => registry.slots[slot].some((profile) => profile.id === registry.active[slot] && profile.is_mock),
  );
  const videoModel = currentVideo?.is_mock ? null : currentVideo?.label;
  const shopName = shop.data?.name?.trim();
  const shopColor = shop.data?.brand_color || "#8F4431";

  return (
    <div className="studio-shell">
      <header className="studio-rail">
        <div className="studio-rail-top">
          <Brand />
          <nav aria-label="主导航" className="studio-nav" style={{ "--active-row": activeNav } as CSSProperties}>
            {activeNav >= 0 && (
              <span className="studio-nav-track" aria-hidden="true">
                <span className="studio-nav-indicator" />
              </span>
            )}
            {NAV_ITEMS.map(({ to, label, icon: Icon }, index) => (
              <Link
                key={to}
                to={to}
                title={to === "/shop" ? shopName || undefined : undefined}
                aria-current={index === activeNav ? (matchPath(to, pathname) ? "page" : "location") : undefined}
              >
                <Icon aria-hidden="true" />
                <span>{label}</span>
                {to === "/works" && totalWorks > 0 && <em className="studio-nav-count">{totalWorks}</em>}
              </Link>
            ))}
          </nav>
        </div>

        <section className="studio-rail-recent" aria-label="最近拍摄">
          <div className="studio-rail-recent-head">
            <h2>最近拍摄</h2>
            {totalWorks > recent.length && <Link to="/works" aria-label="查看全部作品">全部</Link>}
          </div>
          {recent.length > 0 ? (
            <ul className="studio-rail-recent-list">
              {recent.map((project) => {
                const current = pathname === `/p/${project.id}` || pathname === `/film/${project.id}`;
                const tone = project.status === "done" ? "ok" : project.status === "running" ? "run" : "draft";
                const status = project.status === "done" ? "已完成" : project.status === "running" ? "拍摄中" : STEPS[project.step - 1] || "草稿";
                return (
                  <li key={project.id}>
                    <Link to={projectUrl(project)} title={project.title} aria-current={current ? "true" : undefined} className="studio-rail-recent-link">
                      <span className="studio-rail-recent-thumb">
                        {project.thumb ? <img src={project.thumb} alt="" /> : <Film className="size-4 text-muted" aria-hidden="true" />}
                      </span>
                      <span className="min-w-0 flex-1">
                        <b className="block truncate">{project.title}</b>
                        <small className="studio-rail-status">
                          <i className={`studio-dot studio-dot-${tone}`} aria-hidden="true" />
                          {status}
                        </small>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="px-1 py-2 text-xs text-muted" role="status">
              {projects.isPending ? "正在加载作品…" : projects.isError ? "作品加载失败" : "还没有最近作品"}
            </p>
          )}
        </section>

        <div className="studio-rail-footer">
          <button type="button" className="studio-rail-model" onClick={() => setModelsOpen(true)}>
            <span className="studio-rail-model-icon"><SlidersHorizontal className="size-4" /></span>
            <span className="min-w-0 flex-1 text-left">
              <b className="block truncate">模型中心</b>
              <small className="studio-rail-status">
                <i className={`studio-dot ${mock ? "studio-dot-run" : "studio-dot-ok"}`} aria-hidden="true" />
                <span className="min-w-0 truncate">{mock ? "部分为 Mock" : (videoModel || "模型配置")}</span>
              </small>
            </span>
            <ChevronRight className="size-4 text-muted" />
          </button>

          <Link to="/shop" className="studio-rail-shop" title={shopName || "完善店铺资料"}>
            <span className="studio-rail-avatar" style={!shop.data?.logo_url ? { background: shopName ? shopColor : undefined } : undefined}>
              {shop.data?.logo_url ? (
                <img src={shop.data.logo_url} alt="" />
              ) : shopName ? (
                <span>{shopName.slice(0, 1)}</span>
              ) : (
                <Store className="size-4 text-muted" />
              )}
            </span>
            <span className="min-w-0 flex-1">
              <b className="block truncate">{shopName || "完善店铺资料"}</b>
              <small className="block truncate">
                {shopName
                  ? (shop.data?.auto_end_card ? "门店片尾卡已开启" : "点击管理招牌与片尾")
                  : "设置店名与门店片尾"}
              </small>
            </span>
          </Link>
        </div>
      </header>
      <div className="min-w-0">
        {mock && <div className="bg-accent-soft px-4 py-1 text-center text-xs text-secondary">开发模式 · 部分环节为 MOCK，产物带 MOCK 水印。</div>}
        <Suspense fallback={<main className="app-width py-8"><p className="studio-message" role="status"><Spinner /> 正在加载页面…</p></main>}>
          <Outlet />
        </Suspense>
      </div>
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
    </div>
  );
}
