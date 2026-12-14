#!/usr/bin/env python3
"""UserPromptSubmit hook：記錄使用者在這個專案輸入的每一個 prompt。

- logs/prompts.jsonl：每行一筆 JSON
  {"seq", "time_taipei", "prompt", "session_id", "transcript_path"}
- logs/PROMPT_LOG.md：人看得懂的版本
  ## 第 N 輪｜YYYY-MM-DD HH:MM:SS
  > 原文

只用標準函式庫。任何錯誤都只寫進 logs/hook_errors.log，
一律以 exit code 0 結束、不輸出 stdout，確保不會卡住或干擾對話。
"""
import fcntl
import json
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))  # 台灣無日光節約時間，固定 UTC+8


def project_dir():
    d = os.environ.get("CLAUDE_PROJECT_DIR")
    if d:
        return d
    # 後備：本檔位於 <專案>/.claude/hooks/
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    logs = os.path.join(project_dir(), "logs")
    raw = sys.stdin.read()
    if not raw.strip():
        return  # 沒有輸入就不記錄
    data = json.loads(raw)
    prompt = data.get("prompt", "")
    os.makedirs(logs, exist_ok=True)
    now = datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")

    with open(os.path.join(logs, "prompts.jsonl"), "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)  # 同時送出時避免序號重複
        f.seek(0)
        seq = sum(1 for line in f if line.strip()) + 1
        record = {
            "seq": seq,
            "time_taipei": now,
            "prompt": prompt,
            "session_id": data.get("session_id", ""),
            "transcript_path": data.get("transcript_path", ""),
        }
        f.seek(0, os.SEEK_END)
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()

        # 在同一把鎖內寫 Markdown，讓兩份紀錄的序號一致
        quoted = "\n".join("> " + line for line in prompt.splitlines()) or ">"
        with open(os.path.join(logs, "PROMPT_LOG.md"), "a", encoding="utf-8") as md:
            md.write(f"## 第 {seq} 輪｜{now}\n{quoted}\n\n")
        fcntl.flock(f, fcntl.LOCK_UN)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            logs = os.path.join(project_dir(), "logs")
            os.makedirs(logs, exist_ok=True)
            with open(os.path.join(logs, "hook_errors.log"), "a", encoding="utf-8") as ef:
                ef.write(datetime.now(TAIPEI).strftime("[%Y-%m-%d %H:%M:%S] ") + traceback.format_exc() + "\n")
        except Exception:
            pass
    finally:
        sys.exit(0)
