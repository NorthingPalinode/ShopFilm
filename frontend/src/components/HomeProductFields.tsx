import { ImagePlus, Pencil, X } from "lucide-react";
import { useEffect, useRef, useState, type Ref } from "react";
import { Button, inputCls } from "./ui";

export const FACT_LABELS = {
  name: "商品名",
  price: "售价",
  promo: "促销",
  category: "品类",
};
export type ProductFact = keyof typeof FACT_LABELS;
export type ProductFacts = Record<ProductFact, string>;

const EMPTY_FACTS = { name: "补商品名", price: "补售价", promo: "无促销", category: "选品类" };
export const PRODUCT_CATEGORIES = ["饮品", "咖啡", "甜品烘焙", "餐食轻食", "好物零售"];

export function FactChips({ facts, edit }: { facts: ProductFacts; edit: (key: ProductFact) => void }) {
  return (
    <div className="home-fact-chips" role="group" aria-label="可修改的商品信息">
      {(Object.keys(FACT_LABELS) as ProductFact[]).map((key) => {
        const value = key === "price" && facts.price ? `¥${facts.price}` : facts[key];
        return <button key={key} type="button" data-empty={!value} aria-label={`修改${FACT_LABELS[key]}：${value || EMPTY_FACTS[key]}`} onClick={() => edit(key)}>
          <span>{value || EMPTY_FACTS[key]}</span><Pencil aria-hidden="true" />
        </button>;
      })}
    </div>
  );
}

export function FactEditor({ field, initialValue, save, close }: {
  field: ProductFact; initialValue: string; save: (value: string) => void; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initialValue);
  const label = FACT_LABELS[field];
  useEffect(() => {
    const modal = dialog.current;
    if (!modal) return;
    if (!modal.open) modal.showModal();
    input.current?.focus();
  }, []);

  return (
    <dialog ref={dialog} className="home-fact-dialog" aria-labelledby="home-fact-title" onClose={close}>
      <form onSubmit={(event) => {
        event.preventDefault();
        save(value.trim());
        dialog.current?.close();
      }}>
        <div className="home-fact-dialog-head">
          <h2 id="home-fact-title">修改{label}</h2>
          <button type="button" aria-label="关闭" onClick={() => dialog.current?.close()}><X className="size-4" /></button>
        </div>
        <label htmlFor="home-fact-value" className="text-sm font-semibold">{field === "price" ? "售价（元）" : label}</label>
        <input
          id="home-fact-value"
          ref={input}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          maxLength={field === "price" ? 14 : 80}
          inputMode={field === "price" ? "decimal" : undefined}
          pattern={field === "price" ? "[0-9]+([.][0-9]{1,2})?" : undefined}
          title={field === "price" ? "请输入金额，最多保留两位小数" : undefined}
          list={field === "category" ? "home-fact-categories" : undefined}
          placeholder={field === "promo" ? "没有促销可留空" : undefined}
          className={`mt-1 ${inputCls}`}
        />
        {field === "category" && <datalist id="home-fact-categories">{PRODUCT_CATEGORIES.map((category) => <option key={category} value={category} />)}</datalist>}
        <div className="mt-4 flex justify-end"><Button type="submit">保存修改</Button></div>
      </form>
    </dialog>
  );
}

export function HomePhotos({ files, inheritedUrls, change, picker, detailed = false }: {
  files: File[]; inheritedUrls: string[]; change: (files: File[]) => void; picker: Ref<HTMLButtonElement>; detailed?: boolean;
}) {
  const upload = useRef<HTMLInputElement>(null);
  const replace = useRef<HTMLInputElement>(null);
  const [localUrls, setLocalUrls] = useState<string[]>([]);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [dragging, setDragging] = useState(false);
  const urls = files.length ? localUrls : inheritedUrls;
  const active = Math.min(selectedIndex, urls.length - 1);

  useEffect(() => {
    const nextUrls = files.map((file) => URL.createObjectURL(file));
    setLocalUrls(nextUrls);
    return () => nextUrls.forEach((url) => URL.revokeObjectURL(url));
  }, [files]);

  function receive(selected: FileList | null, replacing = false) {
    const images = Array.from(selected ?? []).filter((file) => file.type.startsWith("image/") || !file.type);
    if (!images.length) return;
    if (replacing && files.length) change(files.map((file, index) => index === active ? images[0] : file));
    else {
      change([...files, ...images].slice(0, 3));
      if (!detailed) setSelectedIndex(0);
    }
  }

  function removePhoto() {
    change(files.filter((_, index) => index !== active));
    setSelectedIndex(0);
  }

  return (
    <div className="home-photo-field" data-dragging={dragging}
      onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
      onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        receive(event.dataTransfer.files, files.length >= 3);
      }}>
      <input ref={upload} type="file" accept="image/*" multiple hidden aria-label="商品照片" onChange={(event) => {
        receive(event.currentTarget.files);
        event.currentTarget.value = "";
      }} />
      <input ref={replace} type="file" accept="image/*" hidden aria-label="更换商品照片" onChange={(event) => {
        receive(event.currentTarget.files, true);
        event.currentTarget.value = "";
      }} />
      <button ref={picker} type="button" className="home-photo-picker" onClick={() => (urls.length ? replace : upload).current?.click()}>
        {urls.length ? <><img src={urls[active]} alt={`商品照片 ${active + 1}`} /><strong>更换照片</strong></>
          : <><ImagePlus /><strong>{detailed ? "上传商品照片" : "添加商品照片"}</strong><small>点击或拖入</small></>}
      </button>
      {!detailed && !!files.length && <button type="button" className="home-photo-remove" aria-label="移除当前照片" onClick={removePhoto}><X /></button>}
      {!!urls.length && <div className="home-photo-tools" data-compact={!detailed && files.length === 1}>
        {urls.length > 1 && urls.map((url, index) => <button key={url} type="button" aria-label={`查看第 ${index + 1} 张照片`} aria-pressed={active === index} onClick={() => setSelectedIndex(index)}><img src={url} alt="" /></button>)}
        {!!files.length && files.length < 3 && <button type="button" onClick={() => upload.current?.click()} aria-label="再加一张照片"><ImagePlus /></button>}
        {detailed && !!files.length && <button type="button" aria-label="移除当前照片" onClick={removePhoto}><X /></button>}
      </div>}
    </div>
  );
}
