import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { TemplatePreview } from "../components/TemplatePreview";
import { Button, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { DEFAULT_ASPECT_RATIO, templateCreateUrl } from "../lib/production";

export default function TemplateDetail() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const catalog = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const template = catalog.data?.find((item) => item.id === id);
  const requested = params.get("ratio");
  const ratio = requested === "16:9" || requested === "9:16" ? requested : template?.aspect_ratio ?? DEFAULT_ASPECT_RATIO;
  return <main className="app-width studio-page pb-18">
    <Link to="/library" className="studio-back"><ArrowLeft className="size-4" /> 返回素材模板库</Link>
    {template ? <TemplatePreview template={template} ratio={ratio} onRatioChange={(value) => setParams({ ratio: value }, { replace: true })}>
      <Link to={templateCreateUrl(template, ratio)} className="studio-primary-link">
        用这个模板 <ArrowRight className="size-4" />
      </Link>
    </TemplatePreview> : catalog.isPending
      ? <p className="studio-message" role="status"><Spinner /> 加载模板…</p>
      : <div className="studio-message"><p>{catalog.isError ? "模板加载失败" : "模板不存在"}</p>
        {catalog.isError && <Button size="sm" variant="outline" onClick={() => void catalog.refetch()}>重试</Button>}
      </div>}
  </main>;
}
