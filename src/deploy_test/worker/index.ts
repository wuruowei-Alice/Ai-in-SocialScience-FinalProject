// 最小部署測試的 Worker：先過密碼閘門（worker/gate.ts），通過的請求（含 WebSocket）才轉送到
// 容器內的 Streamlit（port 8501）。沒通過的請求不會碰到 Durable Object，容器不會被叫醒。
// 用 Durable Object Container API（this.ctx.container）；舊的 @cloudflare/containers 套件已 deprecated。
// 寫法依 Cloudflare 官方文件的 get-started 與 WebSocket 範例（2026-12-19 查閱）。
import { DurableObject } from "cloudflare:workers";
import { gate, type GateEnv } from "./gate";

const PORT = 8501;
const INACTIVITY_TIMEOUT_MS = 10 * 60 * 1000; // 沒有連線 10 分鐘後容器關機
const READY_ATTEMPTS = 300; // 每次等 200 ms，最多約 60 秒（加上每次請求逾時 1 秒）

interface Env extends GateEnv {
  STREAMLIT: DurableObjectNamespace<StreamlitContainer>;
}

export class StreamlitContainer extends DurableObject<Env> {
  private starting?: Promise<void>;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    const container = ctx.container;
    if (container?.running) {
      ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
    }
  }

  async fetch(request: Request): Promise<Response> {
    this.starting ??= this.startAndWaitForPort().finally(() => {
      this.starting = undefined;
    });
    await this.starting;

    const url = new URL(request.url);
    url.protocol = "http:";
    url.host = "container";
    const forwarded = new Request(url, request);
    forwarded.headers.delete("host");
    // 直接回傳 port 的回應，才能保留 WebSocket 升級。
    return this.ctx.container!.getTcpPort(PORT).fetch(forwarded);
  }

  private async startAndWaitForPort(): Promise<void> {
    const container = this.ctx.container!;
    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "basic",
        enableInternet: false, // 測試頁不需要外連；正式版要呼叫 Claude API 時改成 true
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
