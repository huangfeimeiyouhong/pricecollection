# -*- coding: utf-8 -*-
"""解析本机托管的 Node 可执行文件路径。
WorkBuddy 升级会替换 versions/ 下的版本目录，写死版本号会导致抓取脚本
报 "No such file or directory"。这里统一按 versions/current 动态解析。
"""
import os
import glob
import shutil

NODE_ROOT = os.path.expanduser("~/.workbuddy/binaries/node/versions")
NODE_PATH = os.path.expanduser("~/.workbuddy/binaries/node/workspace/node_modules")


def _resolve_node():
    cur = os.path.join(NODE_ROOT, "current")
    if os.path.isfile(cur):
        try:
            v = open(cur, encoding="utf-8").read().strip()
        except OSError:
            v = ""
        if v:
            p = os.path.join(NODE_ROOT, v, "bin", "node")
            if os.path.isfile(p):
                return p
    candidates = sorted(glob.glob(os.path.join(NODE_ROOT, "*", "bin", "node")), reverse=True)
    for p in candidates:
        if os.path.isfile(p):
            return p
    return shutil.which("node") or "/usr/local/bin/node"


NODE = _resolve_node()
