// Cloudflare Worker cho nút "Cập nhật" trên web.
// Cần một secret GH_TOKEN: token GitHub chỉ có quyền Actions (đọc và ghi) trên kho san-ma-hot.
const REPO = "leoleetntv-web/san-ma-hot";
const SITE = "https://leoleetntv-web.github.io";
const COOLDOWN_MINUTES = 10;
const WORKFLOW = `https://api.github.com/repos/${REPO}/actions/workflows/web.yml`;

const call = (env, path, init = {}) => fetch(WORKFLOW + path, {
  ...init,
  headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: "application/vnd.github+json", "User-Agent": "san-ma-hot-worker" },
});

export default {
  // Cron Trigger của Cloudflare: lấy toàn bộ khuyến mãi (lịch của GitHub hay bị trễ).
  async scheduled(event, env) {
    const response = await call(env, "/dispatches", { method: "POST", body: JSON.stringify({ ref: "app", inputs: { full: "true" } }) });
    if (!response.ok) throw new Error("dispatch " + response.status);
  },

  async fetch(request, env) {
    const headers = { "Access-Control-Allow-Origin": SITE, "Access-Control-Allow-Methods": "GET, POST", "Cache-Control": "no-store" };
    const reply = (body, status = 200) => Response.json(body, { status, headers });
    if (request.method === "OPTIONS") return new Response(null, { headers });
    if (request.method !== "GET" && request.method !== "POST") return reply({ state: "error" }, 405);
    if (request.method === "POST" && request.headers.get("Origin") !== SITE) return reply({ state: "error" }, 403);

    const github = (path, init) => call(env, path, init);

    const response = await github("/runs?per_page=1");
    if (!response.ok) return reply({ state: "error", code: response.status }, 502);
    const run = (await response.json()).workflow_runs[0];
    const running = Boolean(run) && run.status !== "completed";

    if (request.method === "GET") {
      return reply({ state: running ? "running" : "idle", ok: run?.conclusion === "success" });
    }
    if (running) return reply({ state: "running" });
    if (run && Date.now() - Date.parse(run.created_at) < COOLDOWN_MINUTES * 60000) return reply({ state: "recent" });

    const started = await github("/dispatches", { method: "POST", body: JSON.stringify({ ref: "app" }) });
    return started.ok ? reply({ state: "started" }) : reply({ state: "error", code: started.status }, 502);
  },
};
