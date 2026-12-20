// 密碼閘門：在 Worker 入口檢查通行密碼，沒通過的請求不會碰到 Durable Object（容器不會被叫醒）。
//
// 流程：沒有有效 cookie → 回密碼頁（HTTP 401）→ POST /__gate/login 密碼正確 → 發 cookie →
// 之後的一般請求與 WebSocket 升級請求都靠 cookie 通過。
// cookie 內容是「版本.到期時間.HMAC-SHA256 簽章」，不存在伺服器端；竄改或過期都會驗證失敗。
//
// 專屬連結：/__gate/enter#<通行碼>。給指定的人用，點連結、按一下「進入」就拿到同一種 cookie，不用打密碼。
// 通行碼放在 # 後面，瀏覽器不會把這一段送到伺服器（不進紀錄，也不會出現在 Referer）；
// 頁面上的小程式把它放進表單，按下按鈕才 POST 到 /__gate/login。要按一下，是為了讓通訊軟體的
// 連結預覽機器人只看到一頁說明，不會真的進去。
//
// 寫法依 Cloudflare 官方文件（2026-12-19 查閱）：
//   Web Crypto（HMAC 的 importKey／sign／verify、非標準的 crypto.subtle.timingSafeEqual）
//   https://developers.cloudflare.com/workers/runtime-apis/web-crypto/
//   https://developers.cloudflare.com/workers/examples/protect-against-timing-attacks/
//   https://developers.cloudflare.com/workers/examples/signing-requests/
//   Rate Limiting binding  https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/
//   Secrets 與 .dev.vars   https://developers.cloudflare.com/workers/configuration/secrets/

const COOKIE_NAME = "__Host-gate"; // __Host- 前綴：瀏覽器只接受 Secure、Path=/、沒有 Domain 的寫法
const LOGIN_PATH = "/__gate/login";
const LOGOUT_PATH = "/__gate/logout";
const ENTER_PATH = "/__gate/enter";
const INVITE_PATTERN = /^[A-Za-z0-9_-]{24,200}$/; // 專屬連結的通行碼：至少 24 個可直接放進網址的字元
const GATE_PREFIX = "/__gate/";
const TOKEN_VERSION = "v1";
const DEFAULT_TTL_SECONDS = 12 * 60 * 60; // 沒設 SESSION_TTL_SECONDS 時，打密碼通過後 12 小時內有效
const DEFAULT_INVITE_TTL_SECONDS = 7 * 24 * 60 * 60; // 沒設 INVITE_TTL_SECONDS 時，從專屬連結進來後 7 天內有效
const MIN_TTL_SECONDS = 60;
const MAX_TTL_SECONDS = 7 * 24 * 60 * 60;
const MIN_SECRET_LENGTH = 32; // COOKIE_SECRET 至少 32 個字元
const MIN_PASSWORD_LENGTH = 8;
const MAX_FORM_BYTES = 4096; // 登入表單的大小上限
const RETRY_AFTER_SECONDS = 60; // 與 wrangler.jsonc 裡 ratelimits 的 period 一致

/** Rate Limiting binding 的最小型別（只用到 limit）。 */
interface RateLimiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface GateEnv {
  /** 通行密碼。正式環境用 `wrangler secret put ACCESS_PASSWORD` 設定，本機放 .dev.vars。 */
  ACCESS_PASSWORD?: string;
  /** cookie 簽章金鑰（至少 32 個字元的隨機字串）。換掉它，所有已發出的 cookie 立刻失效。 */
  COOKIE_SECRET?: string;
  /** 專屬連結的通行碼（至少 24 個英數字、- 或 _）。換掉它，發出去的連結全部失效。 */
  INVITE_TOKEN?: string;
  /** 打密碼通過後 cookie 的有效秒數（選填，60 到 604800）。 */
  SESSION_TTL_SECONDS?: string;
  /** 從專屬連結進來後 cookie 的有效秒數（選填，60 到 604800）。專屬連結本身沒有期限，換掉 INVITE_TOKEN 才失效。 */
  INVITE_TTL_SECONDS?: string;
  /** 登入嘗試次數限制（wrangler.jsonc 的 ratelimits）。 */
  LOGIN_LIMITER?: RateLimiter;
}

const encoder = new TextEncoder();

/**
 * 閘門。回傳 Response：請求被擋下或已由閘門處理完，直接回給瀏覽器。
 * 回傳 Request：已通過，可以轉送給 Durable Object（閘門的 cookie 已從標頭拿掉）。
 */
export async function gate(request: Request, env: GateEnv): Promise<Response | Request> {
  const password = env.ACCESS_PASSWORD ?? "";
  const secret = env.COOKIE_SECRET ?? "";
  if (password.length < MIN_PASSWORD_LENGTH || secret.length < MIN_SECRET_LENGTH) {
    // 沒設定好就一律不放行，避免「忘了設密碼＝沒有密碼」。
    console.error("gate: ACCESS_PASSWORD 或 COOKIE_SECRET 沒有設定或太短");
    return text("這個頁面還沒有設定通行密碼，暫時不開放。", 503);
  }
  const ttl = ttlSeconds(env.SESSION_TTL_SECONDS, DEFAULT_TTL_SECONDS);
  const inviteTtl = ttlSeconds(env.INVITE_TTL_SECONDS, DEFAULT_INVITE_TTL_SECONDS);
  const key = await hmacKey(secret);
  const url = new URL(request.url);

  if (url.pathname === LOGIN_PATH) {
    if (request.method === "POST") return handleLogin(request, env, key, password, ttl, inviteTtl);
    return redirect("/");
  }
  if (url.pathname === ENTER_PATH) {
    // 已經通過的人、或沒有啟用專屬連結時，直接回首頁（沒通過的人會在那裡看到密碼頁）。
    if (!inviteToken(env) || (await hasValidCookie(request, key))) return redirect("/");
    return page({ status: 200, ttl: inviteTtl, mode: "invite" });
  }
  if (url.pathname === LOGOUT_PATH) {
    // 只清掉這個瀏覽器的 cookie；cookie 不存在伺服器端，要讓全部 cookie 失效得換 COOKIE_SECRET。
    return page({ status: 200, ttl, notice: "已清除這個瀏覽器的通行紀錄。", clearCookie: true });
  }
  if (url.pathname.startsWith(GATE_PREFIX)) return text("找不到這個頁面。", 404);

  if (!(await hasValidCookie(request, key))) return deny(request, ttl);

  if (isWebSocketUpgrade(request) && !sameOrigin(request, url)) {
    // Streamlit 的來源檢查已關閉（見 Dockerfile），這裡補一道：別的網站不能借使用者的 cookie 開 WebSocket。
    return text("不接受來自其他網站的連線。", 403);
  }
  return withoutGateCookie(request);
}

// ── 登入 ─────────────────────────────────────────────

async function handleLogin(
  request: Request,
  env: GateEnv,
  key: CryptoKey,
  password: string,
  ttl: number,
  inviteTtl: number,
): Promise<Response> {
  const length = Number(request.headers.get("content-length") ?? NaN);
  const type = request.headers.get("content-type") ?? "";
  if (!Number.isFinite(length) || length > MAX_FORM_BYTES || !type.startsWith("application/x-www-form-urlencoded")) {
    return text("表單格式不對。", 400);
  }

  // 每一次嘗試（不論對錯）都先計數，超過就不再比對密碼。
  if (!env.LOGIN_LIMITER) {
    console.error("gate: 沒有 LOGIN_LIMITER binding，拒絕登入");
    return text("登入功能設定不完整，暫時不開放。", 503);
  }
  let allowed = true;
  try {
    ({ success: allowed } = await env.LOGIN_LIMITER.limit({ key: sourceKey(request) }));
  } catch (error) {
    // 計數服務本身出錯時放行這一次（密碼仍要正確），避免 demo 當天被自己的限制鎖在外面。
    console.error("gate: 次數限制檢查失敗，這一次不計數", error);
  }
  if (!allowed) {
    console.warn("gate: 嘗試次數超過限制");
    return page({
      status: 429,
      ttl,
      notice: "嘗試次數太多，請等一分鐘再試。",
      headers: { "retry-after": String(RETRY_AFTER_SECONDS) },
    });
  }

  const form = new URLSearchParams(await request.text());
  const invite = form.get("invite");
  if (invite !== null) {
    // 專屬連結送來的通行碼
    const expected = inviteToken(env);
    if (!expected || !(await constantTimeEqual(invite, expected))) {
      console.warn("gate: 專屬連結的通行碼不對");
      return page({
        status: 401,
        ttl,
        notice: "這個專屬連結已經失效。請向給你連結的人要新的，或改用通行密碼。",
      });
    }
  } else if (!(await constantTimeEqual(form.get("password") ?? "", password))) {
    console.warn("gate: 密碼錯誤");
    return page({ status: 401, ttl, notice: "密碼不對，請再試一次。" });
  }

  // 專屬連結是給指定的人用的，記得比較久；打密碼進來的維持原本的時間。
  const granted = invite !== null ? inviteTtl : ttl;
  const token = await issueToken(key, granted);
  return new Response(null, {
    status: 303,
    headers: {
      location: "/",
      "set-cookie": `${COOKIE_NAME}=${token}; Max-Age=${granted}; Path=/; HttpOnly; Secure; SameSite=Lax`,
      "cache-control": "no-store",
    },
  });
}

/** 固定時間比較。先各自做 SHA-256，長度一定相同，也不會洩漏密碼長度。 */
async function constantTimeEqual(a: string, b: string): Promise<boolean> {
  const [da, db] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(a)),
    crypto.subtle.digest("SHA-256", encoder.encode(b)),
  ]);
  return crypto.subtle.timingSafeEqual(da, db);
}

/** 專屬連結的通行碼；沒設定或格式不對時回 undefined（專屬連結停用，密碼照常可用）。 */
function inviteToken(env: GateEnv): string | undefined {
  const value = env.INVITE_TOKEN ?? "";
  if (INVITE_PATTERN.test(value)) return value;
  if (value) console.error("gate: INVITE_TOKEN 格式不對（要至少 24 個英數字、- 或 _），專屬連結停用");
  return undefined;
}

/**
 * 次數限制用的來源代號：IPv4 用整個位址；IPv6 用前 64 位元（一個使用者通常拿到整段 /64，
 * 只看完整位址的話換一個位址就能重新計數）。
 */
function sourceKey(request: Request): string {
  const ip = request.headers.get("cf-connecting-ip")?.trim().toLowerCase();
  if (!ip) return "unknown"; // 本機 wrangler dev 沒有這個標頭時，全部算同一個來源
  if (!ip.includes(":") || ip.includes(".")) return ip;
  const [head, tail] = ip.split("::");
  const headGroups = head ? head.split(":") : [];
  const tailGroups = tail ? tail.split(":") : [];
  const zeros = tail === undefined ? 0 : Math.max(8 - headGroups.length - tailGroups.length, 0);
  const groups = [...headGroups, ...Array<string>(zeros).fill("0"), ...tailGroups];
  return `${groups.slice(0, 4).map((g) => g.replace(/^0+(?=.)/, "")).join(":")}::/64`;
}

// ── cookie 與簽章 ────────────────────────────────────

let cachedKey: { secret: string; key: Promise<CryptoKey> } | undefined;

function hmacKey(secret: string): Promise<CryptoKey> {
  if (cachedKey?.secret !== secret) {
    cachedKey = {
      secret,
      key: crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, [
        "sign",
        "verify",
      ]),
    };
  }
  return cachedKey.key;
}

async function issueToken(key: CryptoKey, ttl: number): Promise<string> {
  const payload = `${TOKEN_VERSION}.${Math.floor(Date.now() / 1000) + ttl}`;
  const mac = await crypto.subtle.sign("HMAC", key, encoder.encode(payload));
  return `${payload}.${toHex(mac)}`;
}

async function tokenIsValid(key: CryptoKey, token: string): Promise<boolean> {
  const match = /^(v1\.(\d{1,12}))\.([0-9a-f]{64})$/.exec(token);
  if (!match) return false;
  const [, payload, expires, macHex] = match;
  // verify 本身是固定時間比較；先驗簽章，再看期限。
  const signed = await crypto.subtle.verify("HMAC", key, fromHex(macHex), encoder.encode(payload));
  return signed && Number(expires) > Date.now() / 1000;
}

async function hasValidCookie(request: Request, key: CryptoKey): Promise<boolean> {
  for (const [name, value] of cookiePairs(request)) {
    if (name === COOKIE_NAME && (await tokenIsValid(key, value))) return true;
  }
  return false;
}

function cookiePairs(request: Request): [string, string][] {
  const header = request.headers.get("cookie") ?? "";
  return header
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const eq = part.indexOf("=");
      return eq === -1 ? [part, ""] : [part.slice(0, eq), part.slice(eq + 1)];
    });
}

/** 轉送前把閘門的 cookie 拿掉，容器裡的程式看不到它。 */
function withoutGateCookie(request: Request): Request {
  const rest = cookiePairs(request)
    .filter(([name]) => name !== COOKIE_NAME)
    .map(([name, value]) => `${name}=${value}`)
    .join("; ");
  const forwarded = new Request(request);
  if (rest) forwarded.headers.set("cookie", rest);
  else forwarded.headers.delete("cookie");
  return forwarded;
}

function toHex(buffer: ArrayBuffer): string {
  return [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function fromHex(hex: string): Uint8Array {
  const bytes = new Uint8Array(hex.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return bytes;
}

function ttlSeconds(setting: string | undefined, fallback: number): number {
  const value = Number(setting);
  return Number.isInteger(value) && value >= MIN_TTL_SECONDS && value <= MAX_TTL_SECONDS ? value : fallback;
}

// ── 擋下請求時的回應 ─────────────────────────────────

function isWebSocketUpgrade(request: Request): boolean {
  return request.headers.get("upgrade")?.toLowerCase() === "websocket";
}

function sameOrigin(request: Request, url: URL): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return true; // 瀏覽器開 WebSocket 一定會帶 Origin；沒有的是非瀏覽器用戶端，仍要有 cookie
  try {
    return new URL(origin).host === url.host;
  } catch {
    return false;
  }
}

function deny(request: Request, ttl: number): Response {
  const wantsPage =
    (request.method === "GET" || request.method === "HEAD") &&
    !isWebSocketUpgrade(request) &&
    (request.headers.get("accept") ?? "").includes("text/html");
  // 只有瀏覽器開頁面時回密碼頁；程式發的請求（/_stcore/…、WebSocket）回一行字就好。
  return wantsPage ? page({ status: 401, ttl }) : text("需要通行密碼。", 401);
}

function text(body: string, status: number): Response {
  return new Response(body, {
    status,
    headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex" },
  });
}

function redirect(location: string): Response {
  return new Response(null, { status: 303, headers: { location, "cache-control": "no-store" } });
}

interface PageOptions {
  status: number;
  ttl: number;
  notice?: string; // 只放程式裡寫死的句子，不放使用者輸入
  mode?: "password" | "invite"; // invite：專屬連結的落地頁
  clearCookie?: boolean;
  headers?: Record<string, string>;
}

function page({ status, ttl, notice, mode = "password", clearCookie, headers }: PageOptions): Response {
  const nonce = crypto.randomUUID();
  // 只有專屬連結的落地頁有一小段程式（把 # 後面的通行碼放進表單），其他頁面不允許任何程式。
  const scriptSrc = mode === "invite" ? `script-src 'nonce-${nonce}'; ` : "";
  const response = new Response(mode === "invite" ? invitePage(nonce, ttl) : loginPage(nonce, ttl, notice), {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "content-security-policy":
        `default-src 'none'; ${scriptSrc}style-src 'nonce-${nonce}' https://fonts.googleapis.com; ` +
        "font-src https://fonts.gstatic.com; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
      "referrer-policy": "no-referrer",
      "x-content-type-options": "nosniff",
      "x-frame-options": "DENY",
      "x-robots-tag": "noindex",
      ...headers,
    },
  });
  if (clearCookie) {
    response.headers.set("set-cookie", `${COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Lax`);
  }
  return response;
}

function durationText(seconds: number): string {
  if (seconds >= 86400 && seconds % 86400 === 0) return `${seconds / 86400} 天`;
  if (seconds >= 3600) return `${Math.round(seconds / 3600)} 小時`;
  return `${Math.round(seconds / 60)} 分鐘`;
}

// 密碼頁。樣式取自專案視覺語彙（docs/visual-language.md、src/ui/theme.css）：米白平紙、館藏卡、
// 襯線體寫內容、打字機體記欄位、點線分隔、藍黑墨水是唯一強調色。Worker 讀不到本機檔案，所以內嵌。
function shell(nonce: string, title: string, body: string): string {
  return `<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>${title} · 設計參考館員</title>
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=EB+Garamond:wght@400;600&amp;family=Noto+Serif+TC:wght@400;600&amp;family=Courier+Prime:wght@400;700&amp;family=LXGW+WenKai+Mono+TC&amp;display=swap">
<style nonce="${nonce}">
:root {
  color-scheme: light;
  --paper: #f2efe8; --paper-light: #faf8f3; --paper-deep: #e6e2d9;
  --ink: #2a2622; --ink-soft: #564e45; --pencil: #8f8577; --blue-ink: #2d4767;
  --serif: "EB Garamond", "Noto Serif TC", "Songti TC", serif;
  --type: "Courier Prime", "LXGW WenKai Mono TC", "Courier New", monospace;
}
* { box-sizing: border-box; min-width: 0; }
html { background: var(--paper); }
body {
  margin: 0; min-height: 100vh; min-height: 100dvh; display: grid; place-items: center;
  padding: clamp(16px, 5vw, 48px);
  background-color: var(--paper); color: var(--ink);
  font: 17px/1.7 var(--serif); -webkit-font-smoothing: antialiased;
}
.card {
  position: relative; width: 100%; max-width: 27em;
  background: var(--paper-light);
  padding: clamp(20px, 4vw, 30px) clamp(20px, 4.4vw, 34px) clamp(34px, 5vw, 42px);
  border-top: 4px double var(--ink);
  box-shadow: 0 1px 0 rgba(90, 70, 40, .18), 0 10px 18px -12px rgba(70, 52, 28, .45);
}
.card::after {
  content: ""; position: absolute; left: 50%; bottom: 12px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: var(--paper); box-shadow: inset 0 1px 2px rgba(60, 45, 25, .45);
}
.no { margin: 0 0 1.1em; font: 13px/1.5 var(--type); color: var(--ink-soft); text-shadow: .3px .2px 0 rgba(42, 38, 34, .28); }
h1 {
  margin: 0 0 .45em; font: 600 clamp(30px, 7vw, 38px)/1.1 var(--serif);
  text-shadow: 0 0 .6px rgba(42, 38, 34, .45);
}
p { margin: 0 0 1em; text-wrap: pretty; }
hr {
  border: 0; height: 3px; margin: 1.4em 0;
  background: radial-gradient(circle, var(--pencil) 1px, transparent 1.3px) 0 50% / 8px 3px repeat-x;
}
.notice {
  margin: 0 0 1.3em; padding: 7px 11px; border: 1px dotted var(--blue-ink);
  font: 15px/1.6 var(--type); color: var(--blue-ink); text-shadow: .3px .2px 0 rgba(45, 71, 103, .3);
}
label { display: block; font: 14px/1.5 var(--type); color: var(--ink-soft); }
.row { display: flex; align-items: flex-end; gap: 14px; flex-wrap: wrap; }
input {
  flex: 1 1 12em; font: 16px/1.4 var(--type); color: var(--ink); background: transparent;
  border: 0; border-bottom: 1px solid var(--ink); border-radius: 0; padding: 8px 2px; min-height: 44px;
}
button {
  flex: none; font: 15px/1 var(--type); color: var(--ink); background: var(--paper-light);
  border: 1px solid var(--ink); border-radius: 0; padding: 0 20px; min-height: 44px; cursor: pointer;
  box-shadow: 2px 2px 0 var(--ink);
}
button:hover { background: var(--paper-deep); }
button:active { transform: translate(2px, 2px); box-shadow: none; }
:focus-visible { outline: 2px dotted var(--blue-ink); outline-offset: 3px; }
.small { margin: 1.5em 0 0; font-size: 14px; line-height: 1.6; color: var(--ink-soft); }
a { color: var(--blue-ink); text-decoration-style: dotted; text-decoration-thickness: 1.5px; text-underline-offset: 3px; }
a:hover { text-decoration-style: solid; }
[hidden] { display: none !important; }
</style>
</head>
<body>
<main class="card">
  <p class="no">設計參考館員 · 展示頁</p>
${body}
</main>
</body>
</html>`;
}

function loginPage(nonce: string, ttl: number, notice?: string): string {
  return shell(
    nonce,
    "通行密碼",
    `  <h1>請輸入通行密碼</h1>
  <p>這一頁是課程期末專案的展示，要有通行密碼才能進入。</p>
  <hr>
  ${notice ? `<p class="notice" role="alert">${notice}</p>` : ""}
  <form method="post" action="${LOGIN_PATH}">
    <label for="password">通行密碼</label>
    <div class="row">
      <input id="password" name="password" type="password" required autofocus
             autocomplete="current-password" autocapitalize="off" spellcheck="false" maxlength="200">
      <button type="submit">進入</button>
    </div>
  </form>
  <p class="small">通過之後，這個瀏覽器在 ${durationText(ttl)}內不必再輸入。</p>`,
  );
}

// 專屬連結的落地頁：通行碼在網址的 # 後面，小程式把它放進隱藏欄位，並把網址列上的通行碼清掉。
function invitePage(nonce: string, ttl: number): string {
  return shell(
    nonce,
    "專屬連結",
    `  <h1>按一下就能進入</h1>
  <p>這是給你的專屬連結，不用輸入密碼。請不要把連結轉貼到公開的地方。</p>
  <hr>
  <p id="missing" class="notice" role="alert" hidden>這個連結不完整，少了後半段。請重新複製整個連結，或改用<a href="/">通行密碼</a>。</p>
  <noscript><p class="notice">這個瀏覽器沒有開啟 JavaScript，專屬連結用不了。請改用<a href="/">通行密碼</a>。</p></noscript>
  <form id="invite" method="post" action="${LOGIN_PATH}" hidden>
    <input type="hidden" name="invite">
    <button type="submit" autofocus>進入</button>
  </form>
  <p class="small">進入之後，這個瀏覽器在 ${durationText(ttl)}內不必再點連結；過了再點一次同一個連結就可以。連結失效時，可以改用<a href="/">通行密碼</a>。</p>
  <script nonce="${nonce}">
  (function () {
    var missing = document.getElementById("missing");
    var form = document.getElementById("invite");
    function read() {
      var code = location.hash.slice(1);
      if (!code) { missing.hidden = !!form.elements.invite.value; return; }
      form.elements.invite.value = code;
      form.hidden = false;
      missing.hidden = true;
      history.replaceState(null, "", location.pathname); // 把通行碼從網址列拿掉
    }
    read();
    addEventListener("hashchange", read); // 在同一頁改貼完整連結時也要生效
  })();
  </script>`,
  );
}
