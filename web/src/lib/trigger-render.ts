import "server-only";

/**
 * Asks GitHub Actions to rebuild resume PDFs now instead of waiting for the next scheduled run.
 * Does nothing until GITHUB_DISPATCH_TOKEN and GITHUB_REPO are set (deploy phase).
 */
export async function requestRender(): Promise<void> {
  const token = process.env.GITHUB_DISPATCH_TOKEN;
  const repo = process.env.GITHUB_REPO; // "owner/name"
  if (!token || !repo) return;
  try {
    await fetch(`https://api.github.com/repos/${repo}/actions/workflows/worker.yml/dispatches`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json" },
      body: JSON.stringify({ ref: "main", inputs: { task: "render" } }),
    });
  } catch {
    // The scheduled run will pick the change up anyway.
  }
}
