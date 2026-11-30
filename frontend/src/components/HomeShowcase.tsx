import { Pause, Play, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function HomeShowcase() {
  const player = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);

  useEffect(() => {
    const video = player.current;
    if (!video) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const syncMotion = () => {
      if (preference.matches) video.pause();
      else void video.play().catch(() => {});
    };
    syncMotion();
    preference.addEventListener("change", syncMotion);
    return () => preference.removeEventListener("change", syncMotion);
  }, []);

  return (
    <section className="home-hero" aria-labelledby="home-headline">
      <div className="home-hero-copy">
        <h1 id="home-headline">把今天的上新，<br />拍给街坊看。</h1>
        <p>一张商品照片，一句话，<br className="home-mobile-break" />就能拍一条宣传短片。</p>
      </div>
      <figure className="home-showcase" aria-label="冰抹茶拿铁样片">
        <span className="home-sample-label">样片</span>
        <div className="home-phone">
          <video
            ref={player}
            src="/home/matcha-showcase.mp4"
            poster="/home/matcha-poster.jpg"
            aria-label="冰抹茶拿铁样片"
            preload="metadata"
            muted
            loop
            playsInline
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onVolumeChange={(event) => setMuted(event.currentTarget.muted)}
          />
          <div className="home-player-buttons">
            <button type="button" aria-label={playing ? "暂停样片" : "播放样片"} onClick={() => {
              const video = player.current;
              if (!video) return;
              if (video.paused) void video.play().catch(() => {});
              else video.pause();
            }}>{playing ? <Pause /> : <Play />}</button>
            <button type="button" aria-label={muted ? "打开样片声音" : "静音样片"} onClick={() => {
              if (player.current) player.current.muted = !player.current.muted;
            }}>{muted ? <VolumeX /> : <Volume2 />}</button>
          </div>
        </div>
        <figcaption className="home-sample-caption"><strong>冰抹茶拿铁</strong><span>20 秒 · 竖屏</span></figcaption>
      </figure>
    </section>
  );
}
