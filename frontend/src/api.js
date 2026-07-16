const API_BASE = "http://127.0.0.1:8000";

export async function uploadVideo(file) {
  const formData = new FormData();
  formData.append("file", file);
  const resp = await fetch(`${API_BASE}/upload`, { method: "POST", body: formData });
  if (!resp.ok) throw new Error(`Upload failed: ${await resp.text()}`);
  return resp.json(); // { job_id }
}

export async function getStatus(jobId) {
  const resp = await fetch(`${API_BASE}/status/${jobId}`);
  if (!resp.ok) throw new Error(`Status check failed: ${await resp.text()}`);
  return resp.json();
}

export function resultUrl(jobId) {
  return `${API_BASE}/result/${jobId}`;
}