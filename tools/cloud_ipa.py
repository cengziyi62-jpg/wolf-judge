#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端编译 iOS 包并把未签名 ipa 拉回本地。

前提：本机已 git init 并至少有一次提交；GitHub Token 具备 repo + workflow 权限。

用法：
    GH_TOKEN=ghp_xxx python tools/cloud_ipa.py
    GH_TOKEN=ghp_xxx python tools/cloud_ipa.py --name wolf-judge --private
    GH_TOKEN=ghp_xxx python tools/cloud_ipa.py --repo https://github.com/me/wolf-judge

做的事：
    1. 校验 token，建仓库（已存在直接复用）
    2. 推当前项目到 main（token 只出现在临时 remote URL 里，推完立刻还原）
    3. 等 push 触发的 Actions 跑完（macOS 机器上 xcodebuild）
    4. 失败则打印失败的步骤和日志入口
    5. 成功则下载工件、解出 .ipa 放到项目根目录
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

API = "https://api.github.com"
WORKFLOW_FILE = "ios-unsigned-ipa.yml"
ARTIFACT_NAME = "WolfJudge-unsigned-ipa"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(path, token, method="GET", payload=None, accept="application/vnd.github+json", raw=False):
    url = path if path.startswith("http") else API + path
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", accept)
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "wolf-judge-cloud-build")
    if body:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = resp.read()
            return (data if raw else (json.loads(data) if data else {})), resp.headers
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        if e.code == 404:
            return None, None
        raise SystemExit("GitHub API %s %s 失败：%s\n%s" % (method, path, e.code, detail))


def run(cmd, token, check=True):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env)
    out = (proc.stdout + proc.stderr).replace(token, "***")
    if check and proc.returncode != 0:
        raise SystemExit("命令失败：%s\n%s" % (" ".join(cmd[:3]), out[-2000:]))
    return proc.returncode, out


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="wolf-judge")
    ap.add_argument("--repo", default=None, help="已有仓库地址，给了就不新建")
    ap.add_argument("--private", action="store_true")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--out", default="狼人杀法官工具-unsigned.ipa")
    args = ap.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("缺少 GH_TOKEN 环境变量")

    me, _ = call("/user", token)
    if not me:
        raise SystemExit("token 无效")
    login = me["login"]
    log("已登录：%s" % login)

    # 1) 仓库
    if args.repo:
        m = re.search(r"github\.com[/:]([^/]+)/([^/.]+)", args.repo)
        if not m:
            raise SystemExit("--repo 格式不对，应形如 https://github.com/me/wolf-judge")
        owner, name = m.group(1), m.group(2)
        log("使用已有仓库：%s/%s" % (owner, name))
    else:
        owner, name = login, args.name
        repo, _ = call("/repos/%s/%s" % (owner, name), token)
        if repo:
            log("仓库已存在，复用：%s" % repo["html_url"])
        else:
            repo, _ = call("/user/repos", token, "POST", {
                "name": name,
                "private": bool(args.private),
                "description": "狼人杀法官工具（Android APK + iOS 工程）",
                "has_issues": False,
                "has_wiki": False,
                "auto_init": False,
            })
            log("已创建仓库：%s" % repo["html_url"])

    # 2) 推送
    head_sha = run(["git", "rev-parse", "HEAD"], token)[1].strip()
    run(["git", "remote", "remove", "origin"], token, check=False)
    remote = "https://x-access-token:%s@github.com/%s/%s.git" % (token, owner, name)
    run(["git", "remote", "add", "origin", remote], token)
    log("推送代码…")
    code, out = run(["git", "push", "-u", "origin", args.branch], token, check=False)
    if code != 0:
        log("普通推送失败，尝试强制推送（新仓库通常是空的无影响）")
        code, out = run(["git", "push", "-f", "-u", "origin", args.branch], token, check=False)
    run(["git", "remote", "set-url", "origin",
         "https://github.com/%s/%s.git" % (owner, name)], token, check=False)
    if code != 0:
        raise SystemExit("推送失败：\n" + out[-2000:])
    log("推送完成")

    # 3) 等 Actions
    log("等待 Actions 启动（commit %s）…" % head_sha[:7])
    deadline = time.time() + args.timeout
    run_id = None
    while time.time() < deadline:
        runs, _ = call("/repos/%s/%s/actions/runs?per_page=20" % (owner, name), token)
        for r in (runs or {}).get("workflow_runs", []):
            if (r.get("path", "").endswith(WORKFLOW_FILE)
                    and r.get("head_branch") == args.branch
                    and r.get("head_sha") == head_sha):
                run_id = r["id"]
                break
        if run_id:
            break
        time.sleep(5)
    if not run_id:
        raise SystemExit("没等到 workflow 启动，去 %s/actions 看看" % repo_url(owner, name))

    log("run #%s 已启动：%s" % (run_id, repo_url(owner, name) + "/actions/runs/%s" % run_id))
    last = None
    while time.time() < deadline:
        info, _ = call("/repos/%s/%s/actions/runs/%s" % (owner, name, run_id), token)
        status, conclusion = info.get("status"), info.get("conclusion")
        if status != last:
            log("状态：%s" % status)
            last = status
        if status == "completed":
            break
        time.sleep(10)
    else:
        raise SystemExit("编译超时（%d 秒），去 Actions 页面看进度" % args.timeout)

    if info.get("conclusion") != "success":
        jobs, _ = call("/repos/%s/%s/actions/runs/%s/jobs" % (owner, name, run_id), token)
        for job in (jobs or {}).get("jobs", []):
            log("job %s: %s" % (job["name"], job["conclusion"]))
            for step in job.get("steps", []):
                if step.get("conclusion") not in (None, "success", "skipped"):
                    log("  失败步骤：%s" % step["name"])
        raise SystemExit("编译失败，日志：%s" % (repo_url(owner, name) + "/actions/runs/%s" % run_id))

    # 4) 下载工件
    arts, _ = call("/repos/%s/%s/actions/runs/%s/artifacts" % (owner, name, run_id), token)
    target = None
    for a in (arts or {}).get("artifacts", []):
        if a["name"] == ARTIFACT_NAME or a["name"].startswith(ARTIFACT_NAME):
            target = a
            break
    if not target:
        raise SystemExit("这次运行没有产出工件")

    log("下载工件 %s（%d 字节）" % (target["name"], target["size_in_bytes"]))
    blob, _ = call(target["archive_download_url"], token, raw=True,
                   accept="application/vnd.github+json")
    ipa_name = None
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in z.namelist():
            if n.lower().endswith(".ipa"):
                ipa_name = n
                data = z.read(n)
                break
    if not ipa_name:
        raise SystemExit("工件里没有 .ipa")

    out_path = os.path.join(ROOT, args.out)
    with open(out_path, "wb") as f:
        f.write(data)
    log("已保存：%s（%.1f MB）" % (out_path, len(data) / 1048576.0))
    log("Release 直链（iPad 上用全能签可直接下）：%s/releases"
        % repo_url(owner, name))
    print("\nDONE", out_path)


def repo_url(owner, name):
    return "https://github.com/%s/%s" % (owner, name)


if __name__ == "__main__":
    main()
