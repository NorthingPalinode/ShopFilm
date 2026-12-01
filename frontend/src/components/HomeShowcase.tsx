import { ArrowRight, Play, Sparkles, X } from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";

const lattePoster = "/home/dawn-latte-poster.webp";

export function HomeShowcase() {
  const dialog = useRef<HTMLDialogElement>(null);
  const player = useRef<HTMLVideoElement>(null);

  function playSample() {
    dialog.current?.showModal();
    void player.current?.play().catch(() => {});
  }

  return (
    <section className="dashboard-hero" aria-labelledby="dashboard-headline">
      <div className="dashboard-hero-copy">
        <div className="dashboard-hero-brand"><span>ShopFilm AI</span><span aria-hidden="true">·</span><span>小店导演</span></div>
        <h1 id="dashboard-headline">好商品，<span>值得一支<em>好视频</em></span></h1>
        <p><span>上传一张商品照，说一句宣传需求。</span><span>为新品、门店和活动拍一支短片。</span></p>
        <div className="dashboard-hero-actions">
          <Link to="/create" className="studio-primary-link">
            <Sparkles aria-hidden="true" /> 开始创作 <ArrowRight aria-hidden="true" />
          </Link>
          <button type="button" className="dashboard-demo-link" onClick={playSample}>
            <Play aria-hidden="true" /> 观看样片
          </button>
        </div>
      </div>

      <div className="dashboard-showcase">
        <div className="dashboard-showcase-art">
          <img src={lattePoster} alt="暮光拿铁。一杯好咖啡，也是一种生活节奏。日暮咖啡馆 · DAWN COFFEE"
            fetchPriority="high" width={1672} height={941} />
        </div>
        <button type="button" className="dashboard-showcase-caption" onClick={playSample} aria-label="播放日暮咖啡馆小店样片">
          <span className="dashboard-showcase-play"><Play aria-hidden="true" /></span>
          <span><strong>日暮咖啡馆小店样片</strong><small>暮光拿铁 · 横屏</small></span>
          <span className="dashboard-showcase-duration">0:25</span>
        </button>
      </div>

      <dialog ref={dialog} className="dashboard-sample-dialog" aria-labelledby="dashboard-sample-title" onClose={() => player.current?.pause()}>
        <div className="dashboard-sample-head">
          <h2 id="dashboard-sample-title">暮光拿铁</h2>
          <button type="button" aria-label="关闭样片" onClick={() => dialog.current?.close()}><X aria-hidden="true" /></button>
        </div>
        <video ref={player} controls playsInline preload="none" poster={lattePoster} width={1280} height={720}
          aria-label="暮光拿铁样片" src="/home/dawn-latte-showcase.mp4?v=2" />
      </dialog>
    </section>
  );
}
