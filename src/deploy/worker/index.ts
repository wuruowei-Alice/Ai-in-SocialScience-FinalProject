// 正式部署的 Worker：先過密碼閘門（worker/gate.ts），通過的請求（含 WebSocket）才轉送到
// 容器內的 Streamlit（port 8501）。沒通過的請求不會碰到 Durable Object，容器不會被叫醒。
// 和 src/deploy_test/ 的差別：容器規格、允許外連（要呼叫 Claude API）、把 API key 與用量上限傳進容器。
// 用 Durable Object Container API（this.ctx.container）；舊的 @cloudflare/containers 套件已 deprecated。
// 寫法依 Cloudflare 官方文件的 get-started 與 WebSocket 範例（2026-12-19 查閱）。
import { DurableObject } from "cloudflare:workers";
import { gate, type GateEnv } from "./gate";

const PORT = 8501;
const INACTIVITY_TIMEOUT_MS = 2 * 60 * 60 * 1000; // 沒有連線 2 小時後容器關機（睡著不收費；醒著每小時約 0.08 美元）
const WAIT_REFRESH_SECONDS = 3; // 等待頁每幾秒自己重新整理一次
const READY_ATTEMPTS = 600; // 每次等 200 ms，最多約 2 分鐘（加上每次請求逾時 1 秒）；映像檔大，啟動比測試頁慢

interface Env extends GateEnv {
  STREAMLIT: DurableObjectNamespace<StreamlitContainer>;
  /** Claude API key。用 `wrangler secret put ANTHROPIC_API_KEY` 設定；只在這裡傳進容器，不寫進映像檔。 */
  ANTHROPIC_API_KEY: string;
  CHAT_MODEL?: string;
  CHAT_EFFORT?: string;
  PROMPT_VERSION?: string;
  MAX_TURNS_PER_SESSION?: string;
  MAX_TURNS_PER_DAY?: string;
}

// 容器還沒準備好時給瀏覽器看的等待頁。會自己重新整理，容器好了就直接進到介面。
// 樣式內嵌（Worker 讀不到專案的 theme.css），顏色與字型照 docs/visual-language.md。
function waitingPage(): Response {
  const html = `<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="${WAIT_REFRESH_SECONDS}">
<title>館員正在開館 · 設計參考館員</title>
<style>
  html { background: #f2efe8; color: #2a2622; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
    font: 17px/1.7 "Noto Serif TC", "Songti TC", serif; }
  main { max-width: 30em; border-top: 4px double #2a2622; padding-top: 18px; }
  h1 { font-size: 30px; line-height: 1.2; margin: 0 0 10px; }
  p { margin: 0 0 10px; }
  .small { font: 14px/1.6 "Courier New", monospace; color: #564e45; }
  .dots::after { content: "……"; animation: blink 1.4s steps(3, end) infinite; }
  @keyframes blink { 0% { opacity: .2; } 100% { opacity: 1; } }
</style></head>
<body><main>
  <h1>館員正在開館<span class="dots"></span></h1>
  <p>館藏有兩千多張海報，一陣子沒有人來的時候會先收起來。重新打開大約要半分鐘到一分鐘。</p>
  <p class="small">這一頁每 ${WAIT_REFRESH_SECONDS} 秒會自己更新，準備好就會直接進去，不用按任何東西。</p>
</main></body></html>`;
  return new Response(html, {
    status: 200,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function wantsHtmlPage(request: Request): boolean {
  if (request.method !== "GET") return false;
  if (request.headers.get("upgrade")?.toLowerCase() === "websocket") return false;
  return (request.headers.get("accept") ?? "").includes("text/html");
}

export class StreamlitContainer extends DurableObject<Env> {
  private starting?: Promise<void>;
  private ready = false; // 這個物件還活著的期間，確認過容器裡的 Streamlit 可以回應

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    const container = ctx.container;
    if (container?.running) {
      ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
    }
  }

  async fetch(request: Request): Promise<Response> {
    const container = this.ctx.container!;
    if (!container.running) this.ready = false;
    // 容器在跑、只是這個物件剛被重建：問一次就知道，不用讓使用者看等待頁。
    if (!this.ready && container.running && !this.starting && (await this.healthy())) this.ready = true;

    if (!this.ready) {
      this.starting ??= this.startAndWaitForPort()
        .then(() => {
          this.ready = true;
        })
        .finally(() => {
          this.starting = undefined;
        });
      // 開頁面的請求先給等待頁（它會自己重新整理）；其他請求照舊等到容器好。
      if (wantsHtmlPage(request)) {
        this.ctx.waitUntil(this.starting.catch(() => {}));
        return waitingPage();
      }
      await this.starting;
    }

    const url = new URL(request.url);
    url.protocol = "http:";
    url.host = "container";
    const forwarded = new Request(url, request);
    forwarded.headers.delete("host");
    // 直接回傳 port 的回應，才能保留 WebSocket 升級。
    return this.ctx.container!.getTcpPort(PORT).fetch(forwarded);
  }

  private async healthy(): Promise<boolean> {
    try {
      const res = await this.ctx.container!.getTcpPort(PORT).fetch("http://container/_stcore/health", {
        signal: AbortSignal.timeout(1000),
      });
      await res.body?.cancel();
      return res.ok;
    } catch {
      return false;
    }
  }

  private async startAndWaitForPort(): Promise<void> {
    const container = this.ctx.container!;
    if (!container.running) {
      // 只把容器用得到的變數傳進去；沒有設定的就不傳，讓程式用自己的預設值。
      const env: Record<string, string> = { ANTHROPIC_API_KEY: this.env.ANTHROPIC_API_KEY };
      for (const name of ["CHAT_MODEL", "CHAT_EFFORT", "PROMPT_VERSION", "MAX_TURNS_PER_SESSION", "MAX_TURNS_PER_DAY"] as const) {
        const value = this.env[name];
        if (value) env[name] = value;
      }
      container.start({
        image: container.images.base,
        instance: "standard-3", // 2 vCPU、8 GiB（docs/DECISIONS.md 第 34 筆）
        enableInternet: true, // 要連 api.anthropic.com
        env,
      });
    }
    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);

    const port = container.getTcpPort(PORT);
    for (let i = 0; i < READY_ATTEMPTS; i++) {
      try {
        const res = await port.fetch("http://container/_stcore/health", {
          signal: AbortSignal.timeout(1000),
        });
        await res.body?.cancel();
        if (res.ok) return;
      } catch {
        // 容器還沒準備好，繼續等
      }
      await scheduler.wait(200);
    }
    throw new Error("Streamlit 沒有在時限內啟動");
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    // 密碼閘門一定要在取得 Durable Object 之前：回傳 Response 表示被擋下（或是登入、登出頁）。
    const checked = await gate(request, env);
    if (checked instanceof Response) return checked;
    // 所有人共用同一個容器（名稱 main）。
    return env.STREAMLIT.getByName("main").fetch(checked);
  },
};
