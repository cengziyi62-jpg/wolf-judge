#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""持续抢占 macOS runner，出包成功后自动把 ipa 拉回项目根目录。

背景：GitHub 免费账号的 macOS 机器是共享池，高峰期经常出现
「排队满 15 分钟 → 平台直接回收」的情况（表现为 cancelled、runner_name 为空、
一个步骤都没跑）。人工反复触发既慢又容易撞上反滥用限流。

这个脚本做的事：
    1. 盯着当前 HEAD 的最近一次 run
    2. 如果被回收 / 失败，隔一段时间换一个 runner 标签重新 dispatch
    3. 一旦成功，从 Release 资产里下载 ipa 到项目根目录并校验结构

用法：
    GH_TOKEN=ghp_xxx python tools/watch_ipa.py
    GH_TOKEN=ghp_xxx python tools/watch_ipa.py --rounds 20
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
REPO = "/repos/cengziyi62-jpg/wolf-judge"
WORKFLOW = "ios-unsigned-ipa.yml"
LABELS = ["macos-15", "macos-26"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IPA_NAME = "WolfJudge-unsigned.ipa"


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def call(token, path, method="GET", payload=None, raw=False):
    body = json.dumps(payload).encode() if payload is not None else (b"" if method == "POST" else None)
    req = urllib.request.Request(API + path, data=body, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "wolf-judge-watch")
    if body:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
            return resp.status if method == "POST" else (data if raw else (json.loads(data) if data else {}))
    except urllib.error.HTTPError as e:
        return e.code


def head_sha():
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                         capture_output=True, text=True)
    return out.stdout.strip()


def latest_run(token, sha):
    """取该 commit 上最近一次 workflow 运行"""
    runs = call(token, REPO + "/actions/runs?per_page=20")
    if not isinstance(runs, dict):
        return None
    for r in runs.get("workflow_runs", []):
        if r["head_sha"] == sha and r["name"].startswith("Build iOS"):
            return r
    return None


def dispatch(token, label):
    return call(token, "%s/actions/workflows/%s/dispatches" % (REPO, WORKFLOW),
                "POST", {"ref": "main", "inputs": {"runs_on": label}})


def download(token, run):
    """优先从 Release 资产下载（iPad 也能直接点链接下），失败再退工件接口"""
    releases = call(token, REPO + "/releases?per_page=10")
    if isinstance(releases, list):
        for rel in releases:
            for asset in rel.get("assets", []):
                if asset["name"] == IPA_NAME:
                    url = asset["browser_download_url"]
                    dest = os.path.join(ROOT, IPA_NAME)
                    log("从 Release %s 下载 %s" % (rel["tag_name"], asset["size"]))
                    # browser_download_url 对公开仓库无需鉴权
                    req = urllib.request.Request(url)
                    req.add_header("User-Agent", "wolf-judge-watch")
                    with urllib.request.urlopen(req, timeout=180) as resp, open(dest, "wb") as f:
                        f.write(resp.read())
                    return dest
    return None


def verify(path):
    """确认 ipa 结构正常，且二进制里有 LC_CODE_SIGNATURE 槽位"""
    import zipfile
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        must = ["Payload/WolfJudge.app/WolfJudge", "Payload/WolfJudge.app/web/index.html",
                "Payload/WolfJudge.app/Info.plist"]
        missing = [m for m in must if m not in names]
        has_sig_dir = any(n.startswith("Payload/WolfJudge.app/_CodeSignature/") for n in names)
        binary = z.read("Payload/WolfJudge.app/WolfJudge")
    # Mach-O 里找 LC_CODE_SIGNATURE（cmd = 0x1D）
    has_slot = False
    if binary[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
        import struct
        ncmds = struct.unpack_from("<I", binary, 16)[0]
        off = 32 if binary[:4] == b"\xcf\xfa\xed\xfe" else 28
        for _ in range(ncmds):
            cmd, size = struct.unpack_from("<II", binary, off)
            if cmd == 0x1D:
                has_slot = True
                break
            off += size
    return {"missing": missing, "code_signature_dir": has_sig_dir,
            "lc_code_signature": has_slot, "size": os.path.getsize(path)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=24, help="最多重试轮数")
    ap.add_argument("--gap", type=int, default=150, help="被回收后等待秒数")
    args = ap.parse_args()

    token = os.environ.get("GH_TOKEN", "")
    if not token:
        raise SystemExit("需要 GH_TOKEN 环境变量")

    sha = head_sha()
    log("目标 commit %s" % sha[:7])

    for rnd in range(1, args.rounds + 1):
        run = latest_run(token, sha)
        if run is None:
            label = LABELS[(rnd - 1) % len(LABELS)]
            log("第 %d 轮：没有该 commit 的 run，dispatch 到 %s" % (rnd, label))
            dispatch(token, label)
            time.sleep(20)
            continue

        rid, status, concl = run["id"], run["status"], run["conclusion"]
        log("第 %d 轮：run %d -> %s %s" % (rnd, rid, status, concl))

        if status in ("queued", "in_progress"):
            # 等这一轮结果（最多 18 分钟）
            for _ in range(108):
                time.sleep(10)
                d = call(token, "%s/actions/runs/%d" % (REPO, rid))
                if not isinstance(d, dict):
                    continue
                if d["status"] != status:
                    status = d["status"]
                    log("   -> %s %s" % (status, d["conclusion"]))
                if status == "completed":
                    concl = d["conclusion"]
                    break

        if concl == "success":
            log("构建成功，开始下载")
            path = download(token, rid)
            if not path:
                raise SystemExit("成功但下载失败，去 Release 页手动取")
            info = verify(path)
            log("校验结果：%s" % info)
            if info["missing"] or not info["lc_code_signature"]:
                raise SystemExit("ipa 结构异常，别急着装")
            log("已保存 %s（%.1f MB）" % (path, info["size"] / 1048576.0))
            return 0

        # 失败 / 被回收：换池子重试
        label = LABELS[rnd % len(LABELS)]
        log("   %s，%d 秒后换 %s 重试" % (concl or "未知", args.gap, label))
        time.sleep(args.gap)
        dispatch(token, label)
        time.sleep(20)

    log("达到最大轮数仍没出包")
    return 2


if __name__ == "__main__":
    sys.exit(main())
