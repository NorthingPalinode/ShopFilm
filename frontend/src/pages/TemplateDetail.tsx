import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { TemplatePreview } from "../components/TemplatePreview";
import { Button, Spinner } from "../components/ui";
import { api } from "../lib/api";

export default function TemplateDetail() {
  const { id } = useParams();
  const catalog = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const template = catalog.data?.find((item) => item.id === id);
  return <main className="app-width pb-18">
    <Link to="/library" className="studio-back"><ArrowLeft className="size-4" /> 返回素材模板库</Link>
    {template ? <TemplatePreview template={template}>
      <Link to={`/create?template=${encodeURIComponent(template.id)}`} className="studio-primary-link">
        用这个模板 <ArrowRight className="size-4" />
      </Link>
    </TemplatePreview> : catalog.isPending
      ? <p className="studio-message" role="status"><Spinner /> 加载模板…</p>
      : <div className="studio-message"><p>{catalog.isError ? "模板加载失败" : "模板不存在"}</p>
        {catalog.isError && <Button size="sm" variant="outline" onClick={() => void catalog.refetch()}>重试</Button>}
      </div>}
  </main>;
}
