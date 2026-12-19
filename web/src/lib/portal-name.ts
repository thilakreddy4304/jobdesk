import "server-only";

/**
 * How the UI names the job portal that jobs are copied from. Set SOURCE_PORTAL_NAME in the environment
 * (web/.env locally, Vercel in production); the repository itself never names the portal.
 *   short: "Connect your <short> account"   the: "Couldn't log in to <the>"
 */
export function portalName(): { short: string; the: string } {
  const name = process.env.SOURCE_PORTAL_NAME?.trim();
  return name ? { short: name, the: name } : { short: "job portal", the: "the job portal" };
}

export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
