#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Write two WorkBuddy plugin-exported refresh tokens to GitHub Actions Secrets.

The export file is read locally and never copied into the repository or printed.
Secrets are sent to `gh secret set` over stdin. Only domestic WorkBuddy's
`www.codebuddy.cn` / `www.workbuddy.cn` check-in endpoints are accepted.
"""

import argparse
import json
import os
import re
import subprocess
import sys


DEFAULT_DOMAIN = "www.codebuddy.cn"
ALLOWED_DOMAINS = frozenset({"www.codebuddy.cn", "www.workbuddy.cn"})


def _records(document):
    if isinstance(document, list):
        return document
    if isinstance(document, dict) and isinstance(document.get("accounts"), list):
        return document["accounts"]
    raise ValueError("账号导出文件必须是账号数组或包含 accounts 数组的 JSON")


def _plain_token(value, field, account_number):
    if isinstance(value, dict) and value.get("$wbEncrypted") == 1:
        raise ValueError("账号%d的%s是加密信封；云端不能解密，请重新导出可用凭证" % (account_number, field))
    if not isinstance(value, str) or not value.strip():
        return ""
    token = value.strip()
    if token.startswith("{"):
        try:
            parsed = json.loads(token)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("$wbEncrypted") == 1:
            raise ValueError("账号%d的%s是加密信封；云端不能解密，请重新导出可用凭证" % (account_number, field))
    if "\n" in token or "\r" in token:
        raise ValueError("账号%d的%s格式无效" % (account_number, field))
    return token


def load_secrets(export_path):
    with open(export_path, "r", encoding="utf-8") as source:
        document = json.load(source)
    return secrets_from_document(document)


def secrets_from_document(document):
    records = _records(document)
    if len(records) != 2 or not all(isinstance(item, dict) for item in records):
        raise ValueError("请只导出两个 WorkBuddy 账号；文件必须恰有两条账号记录")

    secrets = {}
    for number, record in enumerate(records, start=1):
        refresh = _plain_token(record.get("refresh_token"), "refresh_token", number)
        if not refresh:
            raise ValueError("账号%d缺少长效 refresh_token；请用插件导出已登录且支持长效凭证的账号" % number)
        raw_domain = record.get("domain")
        if raw_domain in (None, ""):
            domain = DEFAULT_DOMAIN
        elif isinstance(raw_domain, str) and raw_domain.strip() in ALLOWED_DOMAINS:
            domain = raw_domain.strip()
        else:
            # Never send a credential to an arbitrary host from an imported file.
            raise ValueError("账号%d不是国内版默认域名；本自动签到脚本仅支持国内版" % number)
        secrets["WB_ACCOUNT_%d_REFRESH_TOKEN" % number] = refresh
        secrets["WB_ACCOUNT_%d_DOMAIN" % number] = domain
    return secrets


def write_secret(repo, name, value):
    try:
        result = subprocess.run(
            ["gh", "secret", "set", name, "--repo", repo],
            input=value.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except FileNotFoundError:
        raise RuntimeError("没有找到 GitHub CLI gh；请先安装并运行 gh auth login")
    if result.returncode != 0:
        # Do not echo stderr: it is not needed to diagnose secret values and may
        # contain user-controlled or credential-adjacent text.
        raise RuntimeError("写入 Secret %s 失败（gh exit %d）" % (name, result.returncode))


def main(argv=None):
    parser = argparse.ArgumentParser(description="从 WorkBuddy 账号导出 JSON 安全写入两个 GitHub Secrets")
    parser.add_argument("--file", required=True, help="插件导出的账号 JSON 文件（仅本机读取）")
    parser.add_argument("--repo", required=True, help="GitHub 仓库 owner/repo")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("--repo 格式必须为 owner/repo")
    if not os.path.isfile(args.file):
        parser.error("账号导出文件不存在")

    try:
        secrets = load_secrets(args.file)
    except (OSError, ValueError, json.JSONDecodeError):
        # Keep errors intentionally generic: parsing errors can quote input.
        print("✗ 无法读取或校验账号导出文件；请确认它是插件导出的两个国内版账号，且含长效凭证。", file=sys.stderr)
        return 2

    print("将为 %s 写入两个账号的 Actions Secrets（不会显示凭证内容）。" % args.repo)
    try:
        for name, value in secrets.items():
            write_secret(args.repo, name, value)
            print("✓ 已写入 %s" % name)
    except RuntimeError as error:
        print("✗ %s" % error, file=sys.stderr)
        return 1
    print("完成。请将导出 JSON 保存在本机安全位置，并从临时目录中删除；不要提交到仓库。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
