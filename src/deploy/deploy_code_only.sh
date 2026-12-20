#!/bin/bash
# 只推程式那一層的部署（做法與限制見 Dockerfile.code-only）。
#
# 用法（在專案根目錄）：
#   .venv/bin/python src/build_deploy_bundle.py
#   source src/deploy_test/docker-env.sh
#   src/deploy/deploy_code_only.sh <底圖的 tag>
# 底圖的 tag 是上一次完整部署時 wrangler 給映像檔的標籤（wrangler-xxxxxxxx），可以用
#   docker images | grep poster-ref-streamlitcontainer-base
# 查到。底圖必須是已經成功推上去的那一個，不然它的各層還是要重傳。
set -euo pipefail
cd "$(dirname "$0")"
TAG="${1:?要給底圖的 tag，例如 wrangler-xxxxxxxx}"

BASE="$(docker images --format '{{.Repository}}:{{.Tag}}' | grep "^registry\.cloudflare\.com/.*/poster-ref-streamlitcontainer-base:${TAG}\$" | head -1)"
if [ -z "$BASE" ]; then
  echo "本機找不到標籤為 ${TAG} 的已推送映像檔" >&2
  exit 1
fi
docker tag "$BASE" poster-ref-base:code-only

# wrangler 的設定檔只能寫死一個 Dockerfile，所以暫時換成薄層的版本，結束時（不論成功失敗）一定換回來。
cp wrangler.jsonc wrangler.jsonc.bak
trap 'mv wrangler.jsonc.bak wrangler.jsonc' EXIT
sed -i.tmp 's#"dockerfile": "./Dockerfile"#"dockerfile": "./Dockerfile.code-only"#' wrangler.jsonc && rm -f wrangler.jsonc.tmp
grep -q 'Dockerfile.code-only' wrangler.jsonc || { echo "設定檔裡找不到要替換的 dockerfile 設定" >&2; exit 1; }

npx wrangler deploy
