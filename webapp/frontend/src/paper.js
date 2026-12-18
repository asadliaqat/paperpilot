/** Fetch a saved manuscript when a completed or reviewable conversation opens. */
export async function loadSavedPaper(job, request) {
  if (!job?.id || !job?.paper_available) return null;
  return request(`/research-jobs/${job.id}/paper`);
}
