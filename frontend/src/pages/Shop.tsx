import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Film, ImagePlus, MapPin, QrCode, Store } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, PageHeading, errMsg, inputCls, Spinner, toast } from "../components/ui";
import { api } from "../lib/api";
import type { ShopProfile } from "../lib/types";

const FIELDS = [
  ["name", "店名", "拾光咖啡", 50],
  ["branch", "分店名（可选）", "大学城店", 50],
  ["address", "地址", "江城市南湖大道 88 号 1 楼", 100],
  ["hours", "营业时间", "09:00–22:00", 60],
  ["tagline", "一句话招牌（可选）", "一杯好咖啡，陪你上完早八", 70],
] as const;

function ShopForm({ initial }: { initial: ShopProfile & { end_card_seconds?: number; max_shots_duration?: number } }) {
  const [profile, setProfile] = useState(initial);
  const cardSeconds = initial.end_card_seconds ?? 3;
  const maxShotsDuration = initial.max_shots_duration ?? 27;
  const client = useQueryClient();
  const sync = (saved: ShopProfile) => {
    client.setQueryData(["shop"], saved);
    void client.invalidateQueries({ queryKey: ["project"] });
    void client.invalidateQueries({ queryKey: ["projects"] });
    void client.invalidateQueries({ queryKey: ["estimate"] });
  };
  const save = useMutation({
    mutationFn: () => api.saveShop(profile),
    onSuccess: (saved) => { sync(saved); setProfile(saved); toast("店铺资料已保存", "info"); },
    onError: (error) => toast(errMsg(error)),
  });
  const upload = useMutation({
    mutationFn: ({ kind, file }: { kind: "logo" | "qr"; file: File }) => api.uploadShop(kind, file),
    onSuccess: (saved) => {
      sync(saved);
      setProfile((current) => ({ ...current, logo_url: saved.logo_url, qr_url: saved.qr_url, brand_color: saved.brand_color }));
    },
    onError: (error) => toast(errMsg(error)),
  });
  const imageControl = (kind: "logo" | "qr", label: string, text: string) => (
    <label className="flex cursor-pointer flex-wrap items-center gap-3 rounded-xl border border-border-warm bg-surface/75 p-3 hover:border-strong focus-within:border-coffee">
      <span className="grid size-14 shrink-0 place-items-center overflow-hidden rounded-xl bg-accent-soft text-coffee">
        {profile[kind === "logo" ? "logo_url" : "qr_url"] ? <img className="size-full object-contain" src={profile[kind === "logo" ? "logo_url" : "qr_url"]!} alt="" /> : kind === "logo" ? <ImagePlus className="size-5" /> : <QrCode className="size-5" />}
      </span>
      <span className="min-w-0 flex-1"><b className="block">{label}</b><small className="text-secondary">{text}</small></span>
      <span className="rounded-xl border border-border-warm px-3 py-1 text-sm">{upload.isPending && upload.variables?.kind === kind ? "上传中" : "上传图片"}</span>
      <input className="sr-only" aria-label={label} type="file" accept="image/png,image/jpeg,image/webp" disabled={upload.isPending} onChange={(event) => { const file = event.target.files?.[0]; if (file) upload.mutate({ kind, file }); event.target.value = ""; }} />
    </label>
  );
  return (
    <div className="grid items-start gap-4 md:grid-cols-[minmax(0,1fr)_minmax(230px,.62fr)] lg:gap-5">
      <Card className="studio-surface p-4 sm:p-6">
        <h2 className="studio-panel-title mb-4 flex items-center gap-2 text-xl font-extrabold"><Store aria-hidden="true" className="size-5 text-coffee" />店铺信息</h2>
        <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
          {imageControl("logo", "店铺 Logo", "正方形最好，会自动取品牌色")}
          <div className="grid gap-3 sm:grid-cols-2">
            {FIELDS.map(([key, label, placeholder, max]) => <label key={key} className={`block text-sm font-medium ${key === "tagline" ? "sm:col-span-2" : ""}`}>{label}
              <input className={`mt-1 ${inputCls}`} value={profile[key]} placeholder={placeholder} maxLength={max} onChange={(event) => setProfile({ ...profile, [key]: event.target.value })} />
            </label>)}
          </div>
          {imageControl("qr", "团购 / 小程序二维码", "放在门店卡右下角")}
          <label className="flex items-center gap-3 text-sm"><input className="h-8 w-10 cursor-pointer" type="color" value={profile.brand_color} onChange={(event) => setProfile({ ...profile, brand_color: event.target.value })} />
            品牌色 <small className="text-muted">从 Logo 取色，可调整</small>
          </label>
          <label className="flex items-start gap-3 rounded-xl bg-subtle p-3">
            <input type="checkbox" className="mt-1 accent-coffee" checked={profile.auto_end_card} onChange={(event) => setProfile({ ...profile, auto_end_card: event.target.checked })} />
            <span><b>每条片子结尾自动加门店卡</b><small className="block text-secondary">约 {cardSeconds} 秒，不占镜头数。开启后镜头最多合计 {maxShotsDuration} 秒。</small></span>
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" loading={save.isPending} disabled={upload.isPending || (profile.auto_end_card && !profile.name.trim())}>保存</Button>
            <Link className="text-sm text-secondary underline" to="/">返回首页</Link>
          </div>
        </form>
      </Card>
      <Card className="studio-surface p-4 sm:p-6 md:sticky md:top-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-1.5"><h2 className="studio-panel-title flex items-center gap-2 text-xl font-extrabold"><Film aria-hidden="true" className="size-5 text-coffee" />门店卡预览</h2><Badge>{profile.auto_end_card ? `结尾 ${cardSeconds} 秒` : "已关闭片尾卡"}</Badge></div>
        <div className="relative mx-auto flex aspect-[9/16] max-w-[300px] items-center overflow-hidden rounded-lg bg-canvas p-[6%] text-center shadow-popover">
          <div className="absolute inset-x-0 top-0 h-[34%]" style={{ background: profile.brand_color }} />
          <div className="relative flex h-[74%] w-full flex-col items-center rounded-lg bg-surface px-3 pt-5 pb-3">
            <div className="grid size-14 shrink-0 place-items-center overflow-hidden rounded-xl bg-accent-soft text-2xl font-bold text-coffee">
              {profile.logo_url ? <img className="size-full object-contain" src={profile.logo_url} alt="" /> : profile.name ? profile.name[0] : <Store className="size-6" />}
            </div>
            <b className="mt-3 line-clamp-2 text-[21px] leading-snug">{profile.name || "店名"}</b>
            {profile.tagline && <p className="mt-1 line-clamp-2 text-[13px] text-secondary">{profile.tagline}</p>}
            <div className="mt-3 space-y-1 text-[12px] leading-tight text-secondary">
              {profile.branch && <p className="line-clamp-1">{profile.branch}</p>}
              {profile.address && <p className="flex items-start justify-center gap-1"><MapPin className="size-3.5" /><span className="line-clamp-2">{profile.address}</span></p>}
              {profile.hours && <p className="flex items-center justify-center gap-1"><Clock className="size-3.5" />{profile.hours}</p>}
            </div>
            {profile.qr_url && <img className="mt-auto size-[26%] self-end object-contain" src={profile.qr_url} alt="团购二维码" />}
          </div>
        </div>
      </Card>
    </div>
  );
}

export default function Shop() {
  const query = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  return <main className="app-width studio-page pb-18">
    <PageHeading title="店铺资料" icon={Store} detail="管理招牌、营业信息和短片结尾的门店卡。" />
    {query.data ? <ShopForm initial={query.data} /> : query.isPending ? <p className="studio-message" role="status"><Spinner /> 正在加载店铺资料…</p> : <div className="studio-message"><p>无法加载店铺资料 · {errMsg(query.error)}</p><Button size="sm" variant="outline" onClick={() => void query.refetch()}>重试</Button></div>}
  </main>;
}
