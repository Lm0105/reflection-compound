#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技能更新检查 (update_check.py)

比对「本地版本」与「SkillHub 已发布版本」，判断该技能是否有更新。

用法:
    python3 scripts/update_check.py          # 检查本技能（按所在目录名推断 slug）
    python3 scripts/update_check.py <slug>   # 检查指定 slug

退出码:
    0   已是最新
    10  有新版本可用
    2   网络 / 配置错误（无法判断）

可配置环境变量:
    SKILLHUB_HANDLE  作者 handle（默认为空，未设置时跳过更新检查）
    SKILLHUB_API     接口根地址（默认 https://api.skillhub.cn）
"""
import json
import os
import re
import sys
import urllib.request

HANDLE = os.environ.get("SKILLHUB_HANDLE", "")
API_ROOT = os.environ.get("SKILLHUB_API", "https://api.skillhub.cn")
SKILLS_API = API_ROOT.rstrip("/") + "/api/v1/users/%s/skills"


def _read_local_version(skill_dir):
    meta = os.path.join(skill_dir, "_meta.json")
    if os.path.isfile(meta):
        try:
            v = json.load(open(meta, encoding="utf-8")).get("version")
            if v:
                return v
        except Exception:
            pass
    md = os.path.join(skill_dir, "SKILL.md")
    if os.path.isfile(md):
        try:
            m = re.search(r"^version:\s*([0-9A-Za-z.\-]+)", open(md, encoding="utf-8").read(), re.M)
            if m:
                return m.group(1)
        except Exception:
            pass
    return None


def _fetch_published(slug):
    req = urllib.request.Request(SKILLS_API % HANDLE, headers={"User-Agent": "skill-update-check"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.load(resp)
    for s in data.get("skills", []) or []:
        if s.get("slug") == slug:
            return s.get("version")
    return None


def _cmp(a, b):
    pa = [int(x) if str(x).isdigit() else 0 for x in str(a).split(".")]
    pb = [int(x) if str(x).isdigit() else 0 for x in str(b).split(".")]
    for i in range(max(len(pa), len(pb))):
        x = pa[i] if i < len(pa) else 0
        y = pb[i] if i < len(pb) else 0
        if x > y:
            return 1
        if x < y:
            return -1
    return 0


def main():
    if not HANDLE:
        print("[update] 未设置 SKILLHUB_HANDLE 环境变量，跳过更新检查")
        return 0
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    slug = sys.argv[1] if len(sys.argv) > 1 else os.path.basename(skill_dir.rstrip("/"))
    local = _read_local_version(skill_dir) or "0.0.0"
    try:
        published = _fetch_published(slug)
    except Exception as e:
        print("[update] %s: 无法连接 SkillHub (%s)" % (slug, e))
        return 2
    if not published:
        print("[update] %s: 未在 SkillHub 找到已发布版本（本地 v%s）" % (slug, local))
        return 0
    if _cmp(published, local) > 0:
        print("[update] %s: 有新版本！已发布 v%s > 本地 v%s" % (slug, published, local))
        print("         获取更新: https://skillhub.cn/skills/%s/%s" % (HANDLE, slug))
        return 10
    print("[update] %s: 已是最新（本地 v%s / 已发布 v%s）" % (slug, local, published))
    return 0


if __name__ == "__main__":
    sys.exit(main())
