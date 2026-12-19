# 讓這個 shell 裡的 docker／wrangler 指令不經過 Docker Desktop 的憑證輔助程式。
# 用法（在專案根目錄）：source src/deploy_test/docker-env.sh
#
# 為什麼：預設的 ~/.docker/config.json 設了 "credsStore": "desktop"，拉映像檔時會執行
# docker-credential-desktop，它會讀 Docker Desktop 自己的 App 資料夾，macOS 因此要求
# 「取用其他 App 的資料」這個範圍很大的權限。改用專案內的 .docker-nocreds/ 當 Docker CLI 設定、
# 並直接指定 daemon 的 socket（在 ~/.docker/run/，不在 App 資料夾裡），就不會碰到那個資料夾。
# 2026-12-19 用 macOS 的 TCC 紀錄實測：預設設定拉映像檔有 1 次存取請求，這個設定是 0 次。
#
# 登入憑證：wrangler deploy 會對 registry.cloudflare.com 執行 docker login。2026-12-19 實測，
# Docker CLI 第一次登入時自動在 .docker-nocreds/config.json 寫入 "credsStore": "osxkeychain"，
# 憑證存進 macOS 鑰匙圈，設定檔裡沒有憑證內容；過程沒有觸發「取用其他 App 的資料」。
# .docker-nocreds/ 已列入 .gitignore。
_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/../.." && pwd)"
export DOCKER_CONFIG="$_ROOT/.docker-nocreds"
export DOCKER_HOST="unix://$HOME/.docker/run/docker.sock"
unset _ROOT
