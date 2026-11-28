import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Store } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { Brand } from "./Brand";

export default function AppShell() {
  const { pathname } = useLocation();
  const providers = useQuery({ queryKey: ["providers"], queryFn: api.providers });
  const shop = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  const mock = Object.entries(providers.data ?? {}).filter(([slot, item]) => slot !== "tts" && item.is_mock);
  return (
    <>
      <header className="sticky top-0 z-40 border-b border-border-warm bg-canvas/95 backdrop-blur-sm">
        <div className="app-width flex h-[64px] items-center gap-3 md:h-[72px] md:gap-14">
          <Brand />
          <nav aria-label="主导航" className="flex h-full items-stretch gap-3 md:gap-10">
            <NavLink end to="/" className={({ isActive }) => `app-nav ${isActive ? "app-nav-active" : ""}`}>创作台</NavLink>
            <NavLink to="/works" className={({ isActive }) => `app-nav ${isActive || /^\/(film|p)\//.test(pathname) ? "app-nav-active" : ""}`}>我的作品</NavLink>
          </nav>
          <NavLink to="/shop" className="ml-auto inline-flex h-10 shrink-0 items-center gap-2 rounded-xl border border-border-warm bg-surface px-2 font-semibold hover:border-strong md:px-3.5" aria-label="店铺资料">
            <Store className="size-[17px]" />
            <span className="hidden max-w-42 truncate sm:inline">{shop.data?.name || "店铺资料"}</span>
            <ChevronDown className="hidden size-4 text-muted sm:block" />
          </NavLink>
        </div>
      </header>
      {mock.length > 0 && <div className="bg-accent-soft px-4 py-1 text-center text-xs text-secondary">开发模式 · 部分环节为 MOCK，产物带 MOCK 水印。</div>}
      <Outlet />
    </>
  );
}
