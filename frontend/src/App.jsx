import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { RotateCcw, Download, AlertCircle } from "lucide-react";
import Header from "./components/Header.jsx";
import UploadZone from "./components/UploadZone.jsx";
import ProcessingTimeline from "./components/ProcessingTimeline.jsx";
import CompareSlider from "./components/CompareSlider.jsx";
import Button from "./components/Button.jsx";
import { uploadVideo, getStatus, resultUrl } from "./api.js";

const fadeUp = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -8 },
  transition: { duration: 0.35, ease: [0.16, 1, 0.3, 1] },
};

export default function App() {
  const [phase, setPhase] = useState("upload"); // upload | processing | done | error
  const [status, setStatus] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [originalUrl, setOriginalUrl] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);
  const pollRef = useRef(null);

  const handleFileSelected = async (file) => {
    setOriginalUrl(URL.createObjectURL(file));
    setErrorMsg(null);
    setPhase("processing");
    try {
      const { job_id } = await uploadVideo(file);
      setJobId(job_id);
    } catch (e) {
      setErrorMsg(e.message);
      setPhase("error");
    }
  };

  useEffect(() => {
    if (!jobId) return;
    pollRef.current = setInterval(async () => {
      try {
        const s = await getStatus(jobId);
        setStatus(s);
        // Backend contract (backend/app/jobs.py Job.to_public_dict): there is
        // no "status" field. Completion is a boolean "done", and success vs.
        // failure is distinguished by "stage" ("done" | "failed") / "error".
        if (s.done) {
          clearInterval(pollRef.current);
          if (s.stage === "failed" || s.error) {
            setErrorMsg(s.error || "Job failed");
            setPhase("error");
          } else {
            setPhase("done");
          }
        }
      } catch (e) {
        clearInterval(pollRef.current);
        setErrorMsg(e.message);
        setPhase("error");
      }
    }, 2000);
    return () => clearInterval(pollRef.current);
  }, [jobId]);

  const reset = () => {
    setPhase("upload");
    setStatus(null);
    setJobId(null);
    setOriginalUrl(null);
    setErrorMsg(null);
  };

  return (
    <div className="min-h-screen bg-paper-soft dark:bg-ink transition-colors duration-300">
      <Header />

      <main className="mx-auto flex max-w-3xl flex-col items-center px-6 pb-24 pt-8 sm:pt-14">
        {phase === "upload" && (
          <motion.div {...fadeUp} className="w-full text-center">
            <p className="eyebrow mb-4">Frame-by-frame restyling</p>
            <h1 className="font-display text-4xl font-semibold leading-[1.1] tracking-tight sm:text-5xl">
              Real footage in.
              <br />
              <span className="text-transparent bg-clip-text bg-gradient-to-r from-teal to-gold">
                Animation out.
              </span>
            </h1>
            <p className="mx-auto mt-4 max-w-md text-muted-light dark:text-muted">
              Upload a clip and get back a restyled cut &mdash; same motion, same
              audio, new look.
            </p>

            <div className="mt-10">
              <UploadZone onFileSelected={handleFileSelected} />
            </div>
          </motion.div>
        )}

        {phase === "processing" && (
          <motion.div
            {...fadeUp}
            className="flex w-full flex-col items-center pt-16"
          >
            <h2 className="font-display text-xl font-medium">
              Restyling your footage
            </h2>
            <div className="mt-10 w-full">
              <ProcessingTimeline status={status} />
            </div>
          </motion.div>
        )}

        {phase === "done" && jobId && (
          <motion.div {...fadeUp} className="flex w-full flex-col items-center pt-8">
            <h2 className="font-display text-xl font-medium">Ready</h2>
            <div className="mt-8 w-full">
              <CompareSlider originalUrl={originalUrl} resultUrl={resultUrl(jobId)} />
            </div>
            <div className="mt-8 flex gap-3">
              <Button
                as="a"
                href={resultUrl(jobId)}
                download
                icon={Download}
              >
                Download
              </Button>
              <Button variant="ghost" icon={RotateCcw} onClick={reset}>
                Restyle another
              </Button>
            </div>
          </motion.div>
        )}

        {phase === "error" && (
          <motion.div
            {...fadeUp}
            className="mt-16 w-full max-w-md rounded-xl border border-danger/30 bg-danger-soft p-6 text-center"
          >
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-danger/15">
              <AlertCircle className="h-5 w-5 text-danger" strokeWidth={2} />
            </div>
            <p className="mt-3 font-display font-medium">Something went wrong</p>
            <p className="mt-1.5 text-sm text-muted-light dark:text-muted">
              {errorMsg}
            </p>
            <Button variant="ghost" className="mt-5" onClick={reset}>
              Try again
            </Button>
          </motion.div>
        )}
      </main>
    </div>
  );
}