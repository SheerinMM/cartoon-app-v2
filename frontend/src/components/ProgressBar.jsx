const STAGE_LABELS = {
  queued: "Queued",
  extracting: "Extracting audio & frames",
  stylizing: "Stylizing frames",
  upscaling: "Upscaling frames",
  reassembling: "Reassembling video",
  done: "Done",
  failed: "Failed",
};

const STAGE_ORDER = ["queued", "extracting", "stylizing", "upscaling", "reassembling", "done"];

export default function ProgressBar({ status }) {
  if (!status) return null;

  const { stage, frame_index: frameIndex, frame_total: frameTotal, message, error } = status;

  const stageIdx = STAGE_ORDER.indexOf(stage);
  const overallPercent =
    stage === "failed"
      ? 0
      : Math.round(
          (Math.max(stageIdx, 0) / (STAGE_ORDER.length - 1)) * 100 *
            0.8 +
            (frameTotal ? (frameIndex / frameTotal) * 20 : 0)
        );

  return (
    <div className="w-full max-w-xl mx-auto">
      <div className="flex items-center justify-between mb-2">
        <span className="text-sm font-medium text-slate-700">
          {STAGE_LABELS[stage] || stage}
        </span>
        {frameTotal > 0 && stage !== "done" && (
          <span className="text-sm text-slate-400">
            frame {frameIndex} of {frameTotal}
          </span>
        )}
      </div>

      <div className="h-3 w-full rounded-full bg-slate-200 overflow-hidden">
        <div
          className={[
            "h-full rounded-full transition-all duration-300",
            stage === "failed" ? "bg-red-500" : "bg-indigo-500",
          ].join(" ")}
          style={{ width: `${stage === "failed" ? 100 : Math.min(overallPercent, 100)}%` }}
        />
      </div>

      <p className={["mt-2 text-sm", error ? "text-red-600" : "text-slate-500"].join(" ")}>
        {error ? `Error: ${error}` : message}
      </p>
    </div>
  );
}
