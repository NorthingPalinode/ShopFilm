import { Check, Film, Maximize, Minimize, Pause, Play, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AspectRatio, Job, Task } from "../lib/types";
import { Badge, Button, Spinner } from "./ui";
import "./FilmPlayer.css";

export interface FilmShot {
  id: string;
  title: string;
  image: string | null;
  task?: Task;
  start: number;
  end: number;
}

function clock(seconds: number) {
  const rounded = Math.floor(seconds);
  return `${Math.floor(rounded / 60)}:${String(rounded % 60).padStart(2, "0")}`;
}

export function FilmPlayer({ preview, poster, shots, updating, ratio }: {
  preview: Job;
  poster?: string;
  shots: FilmShot[];
  updating: boolean;
  ratio: AspectRatio;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const [muted, setMuted] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [playback, setPlayback] = useState<{ id: string; time: number; duration?: number }>();
  const [buffering, setBuffering] = useState(true);
  const [error, setError] = useState(false);
  const time = playback?.id === preview.id ? playback.time : 0;
  const duration = (playback?.id === preview.id ? playback.duration : undefined) ?? preview.duration_sec ?? 0;

  useEffect(() => {
    const sync = () => setFullscreen(document.fullscreenElement === frame.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  function seek(seconds: number) {
    const player = video.current;
    if (!player) return;
    player.currentTime = seconds;
    setPlayback({ id: preview.id, time: seconds, duration: Number.isFinite(player.duration) ? player.duration : undefined });
  }

  function togglePlayback() {
    const player = video.current;
    if (!player) return;
    if (player.paused) void player.play().catch(() => setPlaying(false));
    else player.pause();
  }

  function toggleSound() {
    if (!video.current) return;
    video.current.muted = !video.current.muted;
    setMuted(video.current.muted);
    if (!video.current.muted && video.current.paused) void video.current.play().catch(() => setPlaying(false));
  }

  async function toggleFullscreen() {
    const player = video.current as (HTMLVideoElement & { webkitEnterFullscreen?: () => void }) | null;
    if (document.fullscreenElement === frame.current) await document.exitFullscreen();
    else if (frame.current?.requestFullscreen) {
      try {
        await frame.current.requestFullscreen();
      } catch {
        player?.webkitEnterFullscreen?.();
      }
    } else player?.webkitEnterFullscreen?.();
  }

  return (
    <>
      <div ref={frame} className="film-stage" data-wide={ratio === "16:9"} aria-label="成片播放器">
        <div className="film-stage__screen">
          <video
            ref={video}
            src={preview.url ?? undefined}
            poster={poster}
            autoPlay
            muted={muted}
            loop
            playsInline
            preload="auto"
            aria-label="成片预览"
            onLoadStart={() => { setBuffering(true); setError(false); }}
            onCanPlay={() => setBuffering(false)}
            onWaiting={() => setBuffering(true)}
            onError={() => { setError(true); setBuffering(false); }}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onTimeUpdate={({ currentTarget: player }) => setPlayback({
              id: preview.id, time: player.currentTime, duration: Number.isFinite(player.duration) ? player.duration : undefined,
            })}
          />
          {updating && <span className="film-stage__status" role="status"><Spinner className="size-3.5" /> 预览更新中</span>}
          {buffering && !updating && <span className="film-stage__status" role="status"><Spinner className="size-3.5" /> 正在加载成片…</span>}
          {error && <div className="film-stage__error" role="alert">
            <p>成片暂时无法播放</p>
            <Button size="sm" variant="outline" onClick={() => { video.current?.load(); }}>重新加载</Button>
          </div>}
          <Button className="film-stage__sound" size="sm" disabled={error} icon={muted ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />} onClick={toggleSound}>
            {muted ? "开声音" : "静音"}
          </Button>
        </div>
        <div className="film-stage__controls">
          <button type="button" aria-label={playing ? "暂停" : "播放"} onClick={togglePlayback} disabled={error}>
            {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
          </button>
          <input
            type="range" aria-label="播放进度" aria-valuetext={`${clock(time)} / ${clock(Math.round(duration))}`}
            min={0} max={duration || 1} step={0.01} value={time}
            disabled={error || !duration}
            onChange={(event) => seek(event.currentTarget.valueAsNumber)}
          />
          <span className="whitespace-nowrap text-xs tabular-nums text-secondary" aria-hidden="true">{clock(time)} / {clock(Math.round(duration))}</span>
          <button type="button" aria-label={fullscreen ? "退出全屏" : "全屏"} onClick={() => void toggleFullscreen()}>
            {fullscreen ? <Minimize className="size-4" /> : <Maximize className="size-4" />}
          </button>
        </div>
      </div>
      {shots.length > 0 && (
        <section className="mt-4" aria-label="镜头列表">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <h2 className="text-sm font-semibold text-ink">镜头一览</h2>
            <span className="text-xs text-muted">点击镜头即可跳转</span>
          </div>
          <div className="film-shots">
            {shots.map((shot, index) => (
              <button
                key={shot.id}
                type="button"
                aria-label={`跳到镜头 ${index + 1} · ${shot.title}`}
                aria-current={time >= shot.start && time < shot.end ? "true" : undefined}
                className="film-shot"
                onClick={() => seek(shot.start)}
              >
                <span className="film-shot__image">
                  {shot.image ? <img src={shot.image} alt="" width={192} height={108} /> : <Film className="size-5" />}
                  {shot.task?.url && (
                    <video
                      muted playsInline preload="metadata" aria-hidden="true"
                      src={shot.task.url}
                      poster={shot.image ?? undefined}
                      onLoadedMetadata={({ currentTarget }) => {
                        if (Number.isFinite(currentTarget.duration)) currentTarget.currentTime = currentTarget.duration * 0.4;
                      }}
                    />
                  )}
                  <span className="film-shot__number">{index + 1}</span>
                </span>
                <span className="film-shot__text">
                  <span className="film-shot__title" title={shot.title}>{shot.title}</span>
                  {shot.task?.qc_status === "running" ? <Badge>检查中</Badge> : shot.task?.qc ?
                    <Badge tone={shot.task.qc.passed ? "ok" : "warn"}>{shot.task.qc.passed && <Check className="size-3" />}{shot.task.qc.passed ? "通过" : "建议重拍"}</Badge> :
                    <Badge>暂无质检</Badge>}
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
