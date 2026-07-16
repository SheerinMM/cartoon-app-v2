import { originalUrl, resultUrl } from "../api";

export default function ResultView({ jobId, onReset }) {
  const original = originalUrl(jobId);
  const stylized = resultUrl(jobId);

  return (
    <div className="w-full max-w-4xl mx-auto">
      <h2 className="text-xl font-semibold text-slate-800 mb-4 text-center">
        Your cartoon video is ready
      </h2>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-3">
          <p className="text-sm font-medium text-slate-500 mb-2 text-center">Original</p>
          <video src={original} controls className="w-full rounded-lg bg-black" />
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-slate-200 p-3">
          <p className="text-sm font-medium text-slate-500 mb-2 text-center">Stylized</p>
          <video src={stylized} controls className="w-full rounded-lg bg-black" />
        </div>
      </div>

      <div className="mt-6 flex items-center justify-center gap-4">
        <a
          href={stylized}
          download={`cartoon_${jobId}.mp4`}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-white font-medium hover:bg-indigo-700 transition-colors"
        >
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 12m0 0l4.5-4.5M12 12V3" />
          </svg>
          Download
        </a>
        <button
          onClick={onReset}
          className="rounded-lg border border-slate-300 px-5 py-2.5 text-slate-700 font-medium hover:bg-slate-50 transition-colors"
        >
          Stylize another video
        </button>
      </div>
    </div>
  );
}
