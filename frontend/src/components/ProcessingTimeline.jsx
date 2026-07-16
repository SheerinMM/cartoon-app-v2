import { cn } from "../lib/utils.js";

// Must match backend/app/jobs.py JobStage values exactly ("failed" is
// excluded here since App.jsx routes stage === "failed" to the error
// screen before this component ever renders it).
const STAGES = [
  { key: "queued", label: "Queued" },
  { key: "extracting", label: "Extracting audio & frames" },
  { key: "stylizing", label: "Stylizing" },
  { key: "upscaling", label: "Upscaling" },
  { key: "reassembling", label: "Reassembling" },
  { key: "done", label: "Done" },
];

function pad(n) {
  return String(n).padStart(3, "0");
}

export default function ProcessingTimeline({ status }) {
  const stage = status?.stage || "queued";
  // Backend field names are frame_index / frame_total (see
  // backend/app/jobs.py Job.to_public_dict), not current / total.
  const current = status?.frame_index || 0;
  const total = status?.frame_total || 0;
  const pct = total > 0 ? Math.min(100, (current / total) * 100) : stage === "done" ? 100 : 4;

  const stageIndex = STAGES.findIndex((s) => s.key === stage);
  // Don't silently relabel an unrecognized stage as "Queued" -- fall back
  // to showing the raw stage string instead, and keep the progress dots
  // at position 0 since we don't know where it belongs.
  const activeIndex = stageIndex === -1 ? 0 : stageIndex;
  const activeLabel = stageIndex === -1 ? stage : STAGES[activeIndex].label;

  return (
    <div className="w-full max-w-xl">
      {/* stage eyebrow row */}
      <div className="mb-4 flex items-center justify-between">
        <span className="eyebrow">{activeLabel}</span>
        {stage === "stylizing" && total > 0 && (
          <span className="font-mono text-xs text-muted-light dark:text-muted">
            {pad(current)} / {pad(total)} frames
          </span>
        )}
      </div>

      {/* film-strip progress track with perforation ticks */}
      <div className="relative h-3 w-full overflow-hidden rounded-full bg-ink/8 dark:bg-paper/8">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-teal to-gold transition-all duration-500 ease-out"
          style={{ width: `${pct}%` }}
        />
        {/* sprocket ticks overlaying the track */}
        <div className="absolute inset-0 flex items-center justify-between px-1">
          {Array.from({ length: 24 }).map((_, i) => (
            <div
              key={i}
              className="h-full w-px bg-paper-soft/60 dark:bg-ink/40"
            />
          ))}
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between">
        <span className="font-mono text-xs text-muted-light dark:text-muted">
          {pct.toFixed(0)}%
        </span>
        <span className="font-mono text-xs text-muted-light dark:text-muted">
          {pad(activeIndex + 1)} / {pad(STAGES.length)}
        </span>
      </div>

      <p className="mt-6 text-center text-sm text-muted-light dark:text-muted">
        This can take a few minutes depending on video length.
      </p>
    </div>
  );
}