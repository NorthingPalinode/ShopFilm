import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Film, Layers, LayoutGrid, SlidersHorizontal, Store } from "lucide-react";
import { Suspense, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { projectUrl, STEPS } from "../lib/production";
import { Brand } from "./Brand";
import { ModelSettingsModal } from "./ModelSettingsModal";
import { Spinner } from "./ui";

export default function AppShell() {
  const { pathname } = useLocation();
  const [modelsOpen, setModelsOpen] = useState(false);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  const models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const shop = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.listProjects,
    refetchInterval: (query) => query.state.data?.some((project) => project.status === "running") ? 2000 : false,
  });
  const recentList = (projects.data ?? []).slice(0, 3);
  const totalWorks = projects.data?.length ?? 0;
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
          <nav aria-label="主导航" className="studio-nav">
            <NavLink end to="/">
              <LayoutGrid /> <span>创作台</span>
            </NavLink>
            <NavLink to="/library" className={/^\/templates\//.test(pathname) ? "app-nav-active" : undefined}>
              <Layers /> <span>素材模板库</span>
            </NavLink>
            <NavLink to="/works" className={/^\/(film|p)\//.test(pathname) ? "app-nav-active" : undefined}>
              <Film /> <span className="flex-1">我的作品</span>
              {totalWorks > 0 && <em className="studio-nav-count">{totalWorks}</em>}
            </NavLink>
            <NavLink to="/shop" title={shopName || undefined}>
              <Store /> <span>店铺资料</span>
            </NavLink>
          </nav>
        </div>

        <section className="studio-rail-recent" aria-label="最近拍摄">
          <div className="studio-rail-section-head">
            <p>最近拍摄</p>
            {totalWorks > 3 && <Link to="/works">全部</Link>}
          </div>
          {recentList.length > 0 ? (
            <div className="studio-rail-list">
              {recentList.map((item) => {
                const active = pathname === `/p/${item.id}` || pathname === `/film/${item.id}`;
                const statusTone = item.status === "done" ? "ok" : item.status === "running" ? "run" : "draft";
                const statusLabel = item.status === "done" ? "已完成" : item.status === "running" ? "拍摄中" : (STEPS[item.step - 1] || "草稿");
                return (
                  <Link key={item.id} to={projectUrl(item)} title={item.title} className={active ? "studio-rail-item is-active" : "studio-rail-item"}>
                    <span className="studio-rail-thumb">
                      {item.thumb ? <img src={item.thumb} alt="" /> : <Film className="size-4 text-muted" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <b className="block truncate">{item.title}</b>
                      <small className="studio-rail-status">
                        <i className={`studio-dot studio-dot-${statusTone}`} aria-hidden="true" />
                        {statusLabel}
                      </small>
                    </span>
                  </Link>
                );
              })}
            </div>
          ) : (
            <p className="studio-rail-empty">上传商品图，拍出你的第一支小店短片</p>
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
