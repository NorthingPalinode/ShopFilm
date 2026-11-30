import { useQuery } from "@tanstack/react-query";
import { Clapperboard, Film, Layers, Music, Pause, Play, Sparkles, Volume2 } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AspectRatioControl } from "../components/AspectRatioControl";
import { TemplatePreviewDialog } from "../components/TemplatePreview";
import { Badge, Button, Card, PageHeading, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { aspectCss, DEFAULT_ASPECT_RATIO, goalLabel, templateCover, templateCreateUrl } from "../lib/production";
import type { AspectRatio, FilmTemplate } from "../lib/types";

type TabId = "templates" | "recipes" | "bgm";

const TEMPLATE_FILTERS = [
  ["", "全部"],
  ["new_launch", "新品"],
  ["promotion", "促销"],
  ["seasonal", "时令节日"],
  ["visit", "探店"],
  ["opening", "开业"],
  ["mine", "我的模板"],
];

const PACK_FILTERS = [
  ["", "全部品类"],
  ["drink", "饮品"],
  ["dessert", "甜品烘焙"],
  ["generic", "通用商品"],
];

export default function Library() {
  const navigate = useNavigate();
  const [tab, setTab] = useState<TabId>("templates");
  const [tplFilter, setTplFilter] = useState("");
  const [ratio, setRatio] = useState<AspectRatio>(DEFAULT_ASPECT_RATIO);
  const [packFilter, setPackFilter] = useState("");
  const [openTemplate, setOpenTemplate] = useState<FilmTemplate | null>(null);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const tabListRef = useRef<HTMLDivElement>(null);
  const highlightRef = useRef<HTMLSpanElement>(null);

  const templatesQ = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const recipesQ = useQuery({ queryKey: ["recipes"], queryFn: api.recipes });
  const bgmQ = useQuery({ queryKey: ["bgm"], queryFn: api.bgm });

  useLayoutEffect(() => {
    const rail = tabListRef.current;
    const highlight = highlightRef.current;
    const active = rail?.querySelector<HTMLButtonElement>('[aria-selected="true"]');
    if (!rail || !highlight || !active) return;

    const positionHighlight = () => {
      const track = rail.getBoundingClientRect();
      const button = active.getBoundingClientRect();
      highlight.style.transform = `translate(${button.left - track.left}px, ${button.top - track.top}px)`;
      highlight.style.width = `${button.width}px`;
      highlight.style.height = `${button.height}px`;
      highlight.style.visibility = "visible";
    };

    positionHighlight();
    const observer = new ResizeObserver(positionHighlight);
    observer.observe(rail);
    // A count loading in any tab can move the active tab or cause it to wrap.
    rail.querySelectorAll("button").forEach((button) => observer.observe(button));
    return () => observer.disconnect();
  }, [tab]);

  useEffect(() => {
    return () => {
      audioRef.current?.pause();
    };
  }, []);

  function toggleBgm(id: string, url: string) {
    if (playingId === id) {
      audioRef.current?.pause();
      setPlayingId(null);
      return;
    }
    if (!audioRef.current) {
      audioRef.current = new Audio();
      audioRef.current.addEventListener("ended", () => setPlayingId(null));
    }
    audioRef.current.src = url;
    audioRef.current.currentTime = 0;
    void audioRef.current.play().catch((error: unknown) => {
      if (error instanceof DOMException && error.name === "AbortError") return;
      setPlayingId((current) => current === id ? null : current);
    });
    setPlayingId(id);
  }

  function useTemplate(tpl: FilmTemplate, selectedRatio: AspectRatio) {
    setOpenTemplate(null);
    navigate(templateCreateUrl(tpl, selectedRatio));
  }

  const filteredTemplates = (templatesQ.data ?? []).filter((item) => {
    if (!tplFilter) return true;
    if (tplFilter === "mine") return item.mine;
    return item.goal === tplFilter;
  });

  const filteredRecipes = (recipesQ.data ?? []).filter((item) => !packFilter || (item.packs ?? [item.pack]).includes(packFilter));

  return (
    <main className="app-width studio-page pb-18">
      <PageHeading title="素材模板库" icon={Layers} detail="挑选出片风格、查阅镜头动作或试听背景音乐。" />

      <div ref={tabListRef} className="studio-tabs" role="tablist" aria-label="素材库分类">
        <span ref={highlightRef} className="studio-tab-highlight" aria-hidden="true" />
        <button role="tab" aria-selected={tab === "templates"} onClick={() => setTab("templates")}>
          <Layers className="size-4" /> 风格模板
          {templatesQ.data && <span>{templatesQ.data.length}</span>}
        </button>
        <button role="tab" aria-selected={tab === "recipes"} onClick={() => setTab("recipes")}>
          <Clapperboard className="size-4" /> 镜头动作库
          {recipesQ.data && <span>{recipesQ.data.length}</span>}
        </button>
        <button role="tab" aria-selected={tab === "bgm"} onClick={() => setTab("bgm")}>
          <Music className="size-4" /> 背景音乐库
          {bgmQ.data && <span>{bgmQ.data.length}</span>}
        </button>
      </div>

      {tab === "templates" && (
        <section className="mt-5" aria-label="风格模板">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="studio-filters" role="group" aria-label="筛选模板">
              {TEMPLATE_FILTERS.map(([id, label]) => (
                <button key={id} aria-pressed={tplFilter === id} onClick={() => setTplFilter(id)}>
                  {label}
                </button>
              ))}
            </div>
            <AspectRatioControl label="模板封面画幅" value={ratio} onChange={setRatio} />
          </div>
          {templatesQ.isPending && <p className="studio-message"><Spinner /> 正在加载模板…</p>}
          {templatesQ.isError && (
            <div className="studio-message">
              <p>模板加载失败</p>
              <Button size="sm" variant="outline" onClick={() => void templatesQ.refetch()}>重试</Button>
            </div>
          )}
          {templatesQ.data && (
            <div className="studio-template-grid">
              {filteredTemplates.map((item) => {
                const cover = templateCover(item, ratio);
                return (
                <button key={item.id} className="template-tile" onClick={() => setOpenTemplate(item)}>
                  <div className="template-tile-cover" style={{ aspectRatio: aspectCss(ratio) }}>
                    {cover ? (
                      <img src={cover} alt="" className={item.mine ? "template-tile-custom-cover" : undefined} loading="lazy" />
                    ) : (
                      <Film className="size-7 text-muted" />
                    )}
                    <span className="template-pill-top">{item.shot_count} 镜 · {item.duration} 秒</span>
                  </div>
                  <span className="template-tile-copy">
                    <b className="studio-panel-title text-base">{item.title}</b>
                    <small>{item.mine ? "我的模板" : goalLabel(item.goal)} · {item.category}</small>
                  </span>
                </button>
                );
              })}
              {filteredTemplates.length === 0 && (
                <p className="studio-message col-span-full">该分类下暂时没有模板。</p>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "recipes" && (
        <section className="mt-5" aria-label="镜头动作库">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="studio-filters" role="group" aria-label="筛选镜头动作">
              {PACK_FILTERS.map(([id, label]) => (
                <button key={id} aria-pressed={packFilter === id} onClick={() => setPackFilter(id)}>
                  {label}
                </button>
              ))}
            </div>
          </div>
          <p className="mb-4 text-sm text-secondary">生成分镜时会按商品品类、照片和镜头用途自动选用动作。到「导演模式 → 分镜与首帧」可查看每一镜采用的配方。</p>
          {recipesQ.isPending && <p className="studio-message"><Spinner /> 正在加载镜头动作库…</p>}
          {recipesQ.data && (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {filteredRecipes.map((r) => (
                <Card key={r.id} className="studio-surface p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <b className="studio-panel-title text-base text-ink">{r.name}</b>
                      <Badge tone="neutral">{r.job}</Badge>
                    </div>
                    {r.ref_mode === "none" ? (
                      <Badge tone="ai"><Sparkles className="size-3" /> 工艺/场景·不锁原图</Badge>
                    ) : (
                      <Badge tone="ok">真品·锁商品换机位</Badge>
                    )}
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-secondary">{r.action}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                    <span className="rounded bg-subtle px-2 py-0.5">
                      {packFilter
                        ? PACK_FILTERS.find(([id]) => id === packFilter)?.[1]
                        : PACK_FILTERS.filter(([id]) => (r.packs ?? [r.pack]).includes(id)).map(([, label]) => label).join(" · ")}
                    </span>
                    <span className="rounded bg-subtle px-2 py-0.5">景别：{r.scale}</span>
                    <span className="rounded bg-subtle px-2 py-0.5">运镜：{r.camera}</span>
                    {r.hook && <span className="rounded bg-accent-soft px-2 py-0.5 text-coffee">适合开场</span>}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === "bgm" && (
        <section className="mt-5" aria-label="背景音乐库">
          <p className="mb-4 text-xs text-muted">所有内置配乐均为 Kevin MacLeod (incompetech.com) CC BY 4.0 免版税曲目，可点击在线试听。</p>
          {bgmQ.isPending && <p className="studio-message"><Spinner /> 正在加载音乐库…</p>}
          {bgmQ.data && (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {bgmQ.data.map((track) => {
                const isPlaying = playingId === track.id;
                return (
                  <Card key={track.id} className="studio-surface flex items-center gap-3.5 p-4">
                    <button
                      type="button"
                      className={isPlaying ? "library-play-btn is-playing" : "library-play-btn"}
                      onClick={() => toggleBgm(track.id, track.url)}
                      aria-label={isPlaying ? `暂停 ${track.title}` : `试听 ${track.title}`}
                    >
                      {isPlaying ? <Pause className="size-4" /> : <Play className="size-4" />}
                    </button>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <b className="studio-panel-title min-w-0 truncate text-base text-ink">{track.title}</b>
                        {isPlaying && <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-coffee"><Volume2 className="size-3" /> 试听中</span>}
                      </div>
                      <p className="mt-0.5 text-xs text-secondary">{track.mood}</p>
                      <div className="mt-2 flex flex-wrap gap-1">
                        {(track.tags ?? []).map((tag) => (
                          <span key={tag} className="rounded bg-subtle px-1.5 py-0.5 text-[11px] text-muted">{tag}</span>
                        ))}
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </section>
      )}

      {openTemplate && (
        <TemplatePreviewDialog
          template={openTemplate}
          initialRatio={ratio}
          onDismiss={() => setOpenTemplate(null)}
          onUse={useTemplate}
        />
      )}
    </main>
  );
}
