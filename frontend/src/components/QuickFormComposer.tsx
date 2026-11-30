import { useRef, type ReactNode, type Ref } from "react";
import { GOALS } from "../lib/production";
import { PRODUCT_CATEGORIES, type ProductFact, type ProductFacts } from "./HomeProductFields";
import { toast } from "./ui";

const PROMO_OPTIONS = [
  { key: "none", label: "无促销", value: "" },
  { key: "second_half", label: "新品第二杯半价", value: "新品第二杯半价" },
  { key: "buy1get1", label: "买一送一", value: "买一送一" },
  { key: "flash_sale", label: "限时特价", placeholder: "例：限时特价 19 元 / 开业 8 折" },
  { key: "spend_save", label: "满减优惠", placeholder: "例：满 30 减 5" },
  { key: "custom", label: "自定义促销", placeholder: "例：第二杯 9.9 元" },
] as const;

const SELLING_PRESETS: Record<string, string[]> = {
  饮品: ["现刷现做", "自然分层", "冰爽解腻", "鲜果现切", "低糖清爽", "真材实料"],
  咖啡: ["现磨现萃", "香醇顺滑", "午后提神", "低糖不腻", "自然分层", "拿铁拉花"],
  甜品烘焙: ["每日现烤", "外酥里嫩", "低糖不腻", "动物奶油", "真材实料", "下午茶绝配"],
  餐食轻食: ["现点现做", "热气腾腾", "鲜嫩多汁", "分量实在", "营养均衡", "清爽不腻"],
  好物零售: ["质感出众", "细节精致", "日常百搭", "送礼体面", "高性价比", "现货直发"],
};

type PromoOption = (typeof PROMO_OPTIONS)[number];

export function promoFromText(text: string): PromoOption {
  const value = text.trim();
  if (value === "第二杯半价") return PROMO_OPTIONS[1];
  return PROMO_OPTIONS.find((option) => "value" in option && option.value === value) ?? PROMO_OPTIONS[5];
}

export function normalizePriceNumber(raw: string) {
  return raw.replace(/[^\d.]/g, "").match(/\d+(?:\.\d{0,2})?/)?.[0] ?? "";
}

export function missingQuickFields(facts: ProductFacts, hasPhoto: boolean, promo: PromoOption) {
  const missing: Partial<Record<"photo" | "name" | "price" | "promo", string>> = {};
  if (!hasPhoto) missing.photo = "上传商品照片";
  if (!facts.name.trim()) missing.name = "填写商品名称";
  if (!normalizePriceNumber(facts.price)) missing.price = "填写售价";
  if ("placeholder" in promo && !facts.promo.trim()) missing.promo = `填写${promo.label}内容`;
  return missing;
}

type Props = {
  formRef: Ref<HTMLFormElement>;
  photoCount: number;
  photos: ReactNode;
  facts: ProductFacts;
  updateFact: (field: ProductFact, value: string) => void;
  promo: PromoOption;
  choosePromo: (option: PromoOption) => void;
  goal: string;
  setGoal: (goal: string) => void;
  points: string[];
  setPoints: (points: string[]) => void;
  note: string;
  setNote: (note: string) => void;
  invalid: ReturnType<typeof missingQuickFields>;
  submit: () => void;
};

export function QuickFormComposer({ formRef, photoCount, photos, facts, updateFact, promo, choosePromo, goal, setGoal, points, setPoints, note, setNote, invalid, submit }: Props) {
  const promoInput = useRef<HTMLInputElement>(null);
  const categories = PRODUCT_CATEGORIES.includes(facts.category) ? PRODUCT_CATEGORIES : [...PRODUCT_CATEGORIES, facts.category];
  const presets = SELLING_PRESETS[facts.category] ?? SELLING_PRESETS["饮品"];
  const sellingOptions = Array.from(new Set([...presets, ...points]));
  const needsPromoText = "placeholder" in promo;

  function toggleSellingPoint(point: string) {
    if (points.includes(point)) setPoints(points.filter((item) => item !== point));
    else if (points.length < 3) setPoints([...points, point]);
    else toast("最多勾选 3 个核心卖点", "info");
  }

  return (
    <form id="home-quick-form" className="home-quick-form" ref={formRef} onSubmit={(event) => { event.preventDefault(); submit(); }} noValidate>
      <div className="home-quick-media" data-invalid={!!invalid.photo}>
        <div className="home-quick-label"><strong>商品照片 <span className="home-required" aria-label="必填">*</span></strong><small aria-live="polite">{photoCount} / 3</small></div>
        {photos}
        <small className="home-quick-photo-hint">最多 3 张，建议竖拍原图</small>
      </div>
      <div className="home-quick-fields">
        <div className="home-quick-identity">
          <label><strong>商品 / 饮品名称 <span className="home-required" aria-hidden="true">*</span></strong>
            <input name="name" value={facts.name} onChange={(event) => updateFact("name", event.target.value)} placeholder="例：冰抹茶拿铁" required aria-invalid={!!invalid.name} />
          </label>
          <label><strong>售价（元） <span className="home-required" aria-hidden="true">*</span></strong>
            <input name="price" inputMode="decimal" value={facts.price} onChange={(event) => updateFact("price", normalizePriceNumber(event.target.value))} placeholder="例：22" required aria-invalid={!!invalid.price} />
          </label>
        </div>
        <fieldset>
          <legend>商品品类 <span className="home-required" aria-label="必填">*</span></legend>
          <div className="home-quick-choices">
            {categories.map((category) => <button key={category} type="button" className="choice-chip" aria-pressed={facts.category === category} onClick={() => {
              updateFact("category", category);
              setPoints([]);
            }}>{category}</button>)}
          </div>
        </fieldset>
        <fieldset>
          <legend>促销模式 <span className="home-required" aria-label="必填">*</span></legend>
          <div className="home-quick-choices">
            {PROMO_OPTIONS.map((option) => <button key={option.key} type="button" className="choice-chip" aria-pressed={promo.key === option.key} onClick={() => {
              choosePromo(option);
              if ("placeholder" in option) requestAnimationFrame(() => promoInput.current?.focus());
            }}>{option.label}</button>)}
          </div>
          <input ref={promoInput} name="promo" className="home-quick-promo" aria-label="促销内容" value={facts.promo} disabled={!needsPromoText} required={needsPromoText} aria-invalid={!!invalid.promo} placeholder={needsPromoText ? promo.placeholder : "当前选择无促销，短片不展示优惠标签"} onChange={(event) => updateFact("promo", event.target.value)} />
        </fieldset>
        <fieldset>
          <legend>宣传目标</legend>
          <div className="home-quick-choices">
            {GOALS.map(([key, label]) => <button key={key} type="button" className="choice-chip" aria-pressed={key === goal} onClick={() => setGoal(key)}>{label}</button>)}
          </div>
        </fieldset>
        <fieldset>
          <legend>核心卖点 <small>选填 · 最多 3 项</small></legend>
          <div className="home-quick-choices">
            {sellingOptions.map((point) => <button key={point} type="button" className="choice-chip choice-chip-soft" aria-pressed={points.includes(point)} onClick={() => toggleSellingPoint(point)}>{point}</button>)}
          </div>
        </fieldset>
        <label><strong>一句话补充需求</strong> <small>选填</small>
          <textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} placeholder="例：用午后阳光的感觉，吸引附近学生来打卡" />
        </label>
      </div>
    </form>
  );
}
