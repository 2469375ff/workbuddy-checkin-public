#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run the existing WorkBuddy check-in once for each of two account Secrets.

Only the existing check-in module performs network requests. This wrapper keeps
the two credentials isolated, continues to account 2 if account 1 fails, and
prints only a small allow-list of result fields (never token, response body,
domain, email, account name, or exception text).
"""

import argparse
import json
import os
import re
import sys

import workbuddy_checkin as checkin


ACCOUNT_COUNT = 2
ALLOWED_DOMAINS = frozenset({"www.codebuddy.cn", "www.workbuddy.cn"})
BASE_ENV_NAMES = (
    "WB_REFRESH_TOKEN",
    "WB_ACCESS_TOKEN",
    "WORKBUDDY_ACCESS_TOKEN",
    "WORKBUDDY_TOKEN",
    "WB_DOMAIN",
    "WORKBUDDY_DOMAIN",
    "WORKBUDDY_AUTH_DOMAIN",
    "WB_EXPIRES_AT",
)


def _small_scalar(value):
    """Keep only numeric values suitable for points, balances and HTTP status."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and len(value) <= 16 and re.fullmatch(r"[0-9]+", value):
        return value
    return None


def _safe_business_code(result):
    detail = result.get("detail") or {}
    for field in ("checkin_resp", "status_resp"):
        body = detail.get(field)
        if not isinstance(body, dict):
            continue
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        code = body.get("code", data.get("code"))
        if isinstance(code, (int, float)) and not isinstance(code, bool):
            return str(code)[:16]
        if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,16}", code):
            return code
    return None


def _public_result(index, result):
    """Project a plugin result to safe, non-identifying summary fields."""
    if not isinstance(result, dict):
        result = {}
    detail = result.get("detail") or {}
    status = result.get("status")
    if status not in ("ok", "error"):
        status = "error"
    action = result.get("action")
    if action not in ("clicked", "skip_already_signed", "skip_check_only", "failed"):
        action = "failed"
    row = {
        "account": index,
        "status": status,
        "action": action,
    }
    points = _small_scalar(result.get("points"))
    balance = _small_scalar(result.get("balance"))
    status_http = _small_scalar(detail.get("status_http"))
    checkin_http = _small_scalar(detail.get("checkin_http"))
    code = _safe_business_code(result)
    if points is not None:
        row["points"] = points
    if balance is not None:
        row["balance"] = balance
    if status_http is not None:
        row["status_http"] = status_http
    if checkin_http is not None:
        row["checkin_http"] = checkin_http
    if code is not None:
        row["code"] = code
    return row


def _account_credentials(index, environ=None):
    environ = os.environ if environ is None else environ
    prefix = "WB_ACCOUNT_%d_" % index
    refresh = (environ.get(prefix + "REFRESH_TOKEN") or "").strip()
    access = (environ.get(prefix + "ACCESS_TOKEN") or "").strip()
    domain = (environ.get(prefix + "DOMAIN") or "").strip()
    return refresh, access, domain


def run_account(index, check_only=False, runner=None, environ=None):
    """Run one account with its credentials mapped to the legacy script inputs."""
    environ = os.environ if environ is None else environ
    refresh, access, domain = _account_credentials(index, environ)
    if not refresh and not access:
        return {
            "account": index,
            "status": "error",
            "action": "failed",
            "code": "credentials_missing",
        }
    if domain and domain not in ALLOWED_DOMAINS:
        return {
            "account": index,
            "status": "error",
            "action": "failed",
            "code": "unsupported_domain",
        }

    runner = checkin.run if runner is None else runner
    saved = {name: environ.get(name) for name in BASE_ENV_NAMES}
    try:
        for name in BASE_ENV_NAMES:
            environ.pop(name, None)
        if refresh:
            environ["WB_REFRESH_TOKEN"] = refresh
        else:
            environ["WB_ACCESS_TOKEN"] = access
        if domain:
            environ["WB_DOMAIN"] = domain
        result = runner(check_only)
        if runner is checkin.run:
            # Preserve the single-account script's optional notifications and
            # local log behavior, while keeping their contents out of Actions.
            try:
                if not check_only:
                    if isinstance(result, dict) and result.get("status") == "ok":
                        checkin.notify_success(result)
                    else:
                        checkin.notify_failure(result)
                checkin.notify_system(result)
                checkin.write_log(result)
            except Exception:
                pass
        return _public_result(index, result)
    except Exception:
        # Do not print exception text: libraries can include request details.
        return {
            "account": index,
            "status": "error",
            "action": "failed",
            "code": "runner_exception",
        }
    finally:
        for name, value in saved.items():
            if value is None:
                environ.pop(name, None)
            else:
                environ[name] = value


def run_all(check_only=False, runner=None, environ=None):
    rows = [
        run_account(index, check_only=check_only, runner=runner, environ=environ)
        for index in range(1, ACCOUNT_COUNT + 1)
    ]
    status = "ok" if all(row["status"] == "ok" for row in rows) else "error"
    return {"status": status, "accounts": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run WorkBuddy check-in for two accounts")
    parser.add_argument("--check-only", action="store_true", help="query status only; do not claim")
    args = parser.parse_args(argv)
    result = run_all(check_only=args.check_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
