import { Check, ChevronDown, SlidersHorizontal, Sparkles } from "lucide-react";
import { useEffect, useState, type ReactNode, type Ref } from "react";
import { api } from "../lib/api";
import { GOALS } from "../lib/production";
import type { ProjectState } from "../lib/types";
import { FactChips, type ProductFact, type ProductFacts } from "./HomeProductFields";
import { Spinner } from "./ui";

export const EXAMPLE_PROMPT = "刚上新黑糖珍珠鲜奶，18 元，第二杯半价。";
export const EXAMPLE_FACTS: ProductFacts = { name: "黑糖珍珠鲜奶", price: "18", promo: "第二杯半价", category: "饮品" };

type Analysis = {
  files: File[];
  inheritedImages?: ProjectState["images"];
  prompt: string;
  details: Awaited<ReturnType<typeof api.analyzeQuick>> | null;
};

export function useSentenceAnalysis(active: boolean, photos: File[], inheritedImages: ProjectState["images"] | undefined, prompt: string) {
  const [analysis, setAnalysis] = useState<Analysis>();
  const hasPhoto = !!(photos.length || inheritedImages?.length);
  const canAnalyze = hasPhoto && !!prompt;
  const samePhotos = analysis?.files === photos && analysis.inheritedImages === inheritedImages;
  const current = samePhotos && analysis.prompt === prompt;
  const sameProduct = samePhotos || analysis?.files.some((file) => photos.includes(file));

  useEffect(() => {
    if (!active || !canAnalyze || current) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(45000)]);
      try {
        const files = photos.length ? photos : await Promise.all((inheritedImages ?? []).map(async (image) => {
          const response = await fetch(image.url, { signal });
          if (!response.ok) throw new Error("照片无法读取");
          const blob = await response.blob();
          return new File([blob], "product.jpg", { type: blob.type });
        }));
        const details = await api.analyzeQuick(files, prompt, signal);
        if (!controller.signal.aborted) setAnalysis({ files: photos, inheritedImages, prompt, details });
      } catch {
        if (!controller.signal.aborted) setAnalysis({ files: photos, inheritedImages, prompt, details: null });
      }
    }, 850);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [active, canAnalyze, current, photos, inheritedImages, prompt]);

  return {
    hasPhoto,
    analyzing: active && canAnalyze && !current,
    finished: current,
    // Retain suggestions while editing a sentence or adding photos of the same product.
    suggestions: sameProduct ? analysis?.details : undefined,
  };
}

type Props = {
  photos: ReactNode;
  prompt: string;
  setPrompt: (prompt: string) => void;
  promptRef: Ref<HTMLTextAreaElement>;
  facts: ProductFacts;
  showFacts: boolean;
  showManual: () => void;
  editFact: (field: ProductFact) => void;
  recognized: boolean;
  analyzing: boolean;
  finished: boolean;
  hasPhoto: boolean;
  goal: string;
  setGoal: (goal: string) => void;
  points: string;
  setPoints: (points: string) => void;
  note: string;
  setNote: (note: string) => void;
};

export function SentenceComposer({ photos, prompt, setPrompt, promptRef, facts, showFacts, showManual, editFact, recognized, analyzing, finished, hasPhoto, goal, setGoal, points, setPoints, note, setNote }: Props) {
  const hint = analyzing ? "正在整理商品信息…"
    : recognized ? "识别建议 · 点击可改"
    : showFacts && facts.name ? "商品信息 · 点击可改"
    : finished ? "暂时没能识别，请点击胶囊填写"
    : hasPhoto ? "写一句宣传需求，或手动填写商品信息"
    : "照片和一句话填好后，AI 会整理商品信息";
  return <>
    <div className="home-entry">
      {photos}
      <div className="home-brief">
        <label htmlFor="home-prompt">你想怎么宣传？</label>
        <textarea ref={promptRef} id="home-prompt" rows={2} maxLength={240} value={prompt} placeholder={`例：${EXAMPLE_PROMPT}`} onChange={(event) => setPrompt(event.target.value)} />
      </div>
    </div>
    <div className="home-facts">
      <div className="home-fact-status" data-ready={recognized && !analyzing}>
        <span role="status">{analyzing ? <Spinner /> : recognized ? <Check /> : <Sparkles />}{hint}</span>
        {!showFacts && <button type="button" className="home-inline-action" onClick={showManual}>手动填写</button>}
      </div>
      {showFacts && <FactChips facts={facts} edit={editFact} />}
    </div>
    <details className="home-more">
      <summary><SlidersHorizontal />更多设置<ChevronDown /></summary>
      <div className="home-extra">
        <label>宣传目标<select value={goal} onChange={(event) => setGoal(event.target.value)}>{GOALS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        <label>卖点 <small>选填</small><input maxLength={80} value={points} onChange={(event) => setPoints(event.target.value)} placeholder="例：鲜奶打底、现煮珍珠" /></label>
        <label className="home-extra-note">补充需求 <small>选填</small><textarea rows={2} maxLength={180} value={note} onChange={(event) => setNote(event.target.value)} placeholder="例：画面用午后阳光的感觉" /></label>
      </div>
    </details>
  </>;
}
