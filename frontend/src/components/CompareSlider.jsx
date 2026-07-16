import { useCallback, useEffect, useRef, useState } from "react";
import { Play, Pause, GripVertical } from "lucide-react";

function formatTime(t) {
  if (!isFinite(t)) return "00:00";
  const m = Math.floor(t / 60);
  const s = Math.floor(t % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export default function CompareSlider({ originalUrl, resultUrl }) {
  const containerRef = useRef(null);
  const origVideoRef = useRef(null);
  const stylVideoRef = useRef(null);
  const [split, setSplit] = useState(50);
  const [dragging, setDragging] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);

  const updateFromClientX = useCallback((clientX) => {
    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setSplit(Math.min(100, Math.max(0, pct)));
  }, []);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e) => {
      const x = e.touches ? e.touches[0].clientX : e.clientX;
      updateFromClientX(x);
    };
    const onUp = () => setDragging(false);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("touchmove", onMove);
    window.addEventListener("mouseup", onUp);
    window.addEventListener("touchend", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("mouseup", onUp);
      window.removeEventListener("touchend", onUp);
    };
  }, [dragging, updateFromClientX]);

  const togglePlay = () => {
    const o = origVideoRef.current;
    const s = stylVideoRef.current;
    if (!o || !s) return;
    if (playing) {
      o.pause();
      s.pause();
    } else {
      o.currentTime = s.currentTime;
      o.play();
      s.play();
    }
    setPlaying(!playing);
  };

  return (
    <div className="w-full max-w-2xl">
      <div
        ref={containerRef}
        className="relative aspect-video select-none overflow-hidden rounded-xl bg-black shadow-card dark:shadow-card-dark"
      >
        {/* stylized -- base layer, full width */}
        <video
          ref={stylVideoRef}
          src={resultUrl}
          className="absolute inset-0 h-full w-full object-contain"
          onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
          onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
          onEnded={() => setPlaying(false)}
          playsInline
        />

        {/* original -- clipped overlay, revealed by drag */}
        <div
          className="absolute inset-0 h-full w-full overflow-hidden"
          style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}
        >
          <video
            ref={origVideoRef}
            src={originalUrl}
            className="h-full w-full object-contain"
            muted
            playsInline
          />
        </div>

        {/* corner labels */}
        <span className="eyebrow absolute left-3 top-3 rounded bg-black/50 px-2 py-1 text-paper">
          Original
        </span>
        <span className="eyebrow absolute right-3 top-3 rounded bg-black/50 px-2 py-1 text-paper">
          Stylized
        </span>

        {/* drag handle */}
        <div
          className="absolute inset-y-0 z-10 flex w-0 cursor-ew-resize items-center justify-center"
          style={{ left: `${split}%` }}
          onMouseDown={() => setDragging(true)}
          onTouchStart={() => setDragging(true)}
        >
          <div className="absolute inset-y-0 w-px bg-paper/70" />
          <div className="relative flex h-9 w-9 items-center justify-center rounded-full bg-paper shadow-card">
            <GripVertical className="h-4 w-4 text-ink" strokeWidth={2} />
          </div>
        </div>

        {/* play/pause */}
        <button
          onClick={togglePlay}
          aria-label={playing ? "Pause" : "Play"}
          className="absolute bottom-3 left-3 z-10 flex h-9 w-9 items-center justify-center rounded-full bg-black/60 text-paper transition-colors hover:bg-black/75"
        >
          {playing ? (
            <Pause className="h-4 w-4" strokeWidth={2} />
          ) : (
            <Play className="ml-0.5 h-4 w-4" strokeWidth={2} />
          )}
        </button>

        {/* timecode readout */}
        <span className="absolute bottom-3 right-3 z-10 rounded bg-black/60 px-2 py-1 font-mono text-xs text-paper">
          {formatTime(time)} / {formatTime(duration)}
        </span>
      </div>

      <p className="mt-3 text-center text-xs text-muted-light dark:text-muted">
        Drag the handle to compare &middot; tap play to preview both in sync
      </p>
    </div>
  );
}