import { useRef, useState } from "react";
import { UploadCloud, Film } from "lucide-react";
import { cn } from "../lib/utils.js";

export default function UploadZone({ onFileSelected, error }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  const handleFiles = (files) => {
    if (files && files.length > 0) onFileSelected(files[0]);
  };

  return (
    <div className="w-full">
      <div
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => inputRef.current?.click()}
        className={cn(
          "group relative cursor-pointer overflow-hidden rounded-xl border-2 border-dashed transition-all duration-200",
          "px-8 py-16 sm:py-20",
          dragging
            ? "border-gold bg-gold-soft"
            : "border-line-light bg-paper-card hover:border-muted-light dark:border-line dark:bg-ink-elevated dark:hover:border-muted"
        )}
      >
        {/* sprocket holes, subtle, top and bottom -- film-reel motif */}
        <div className="pointer-events-none absolute inset-x-0 top-0 flex h-3 justify-center gap-6 opacity-[0.07]">
          {Array.from({ length: 14 }).map((_, i) => (
            <div key={i} className="h-1.5 w-1.5 rounded-full bg-current" />
          ))}
        </div>
        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex h-3 justify-center gap-6 opacity-[0.07]">
          {Array.from({ length: 14 }).map((_, i) => (
            <div key={i} className="h-1.5 w-1.5 rounded-full bg-current" />
          ))}
        </div>

        <input
          ref={inputRef}
          type="file"
          accept="video/*"
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />

        <div className="flex flex-col items-center text-center">
          <div
            className={cn(
              "mb-5 flex h-14 w-14 items-center justify-center rounded-full transition-colors",
              dragging
                ? "bg-gold text-ink"
                : "bg-ink/5 text-muted-light dark:bg-paper/5 dark:text-muted"
            )}
          >
            {dragging ? (
              <Film className="h-6 w-6" strokeWidth={2} />
            ) : (
              <UploadCloud className="h-6 w-6" strokeWidth={2} />
            )}
          </div>
          <p className="font-display text-base font-medium">
            {dragging ? "Drop it in" : "Load your footage"}
          </p>
          <p className="mt-1.5 text-sm text-muted-light dark:text-muted">
            Drag a video here, or click to browse
          </p>
          <p className="eyebrow mt-4">MP4 &middot; MOV &middot; AVI &middot; MKV &middot; WEBM</p>
        </div>
      </div>

      {error && (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}