#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import workbuddy_checkin_multi as multi
import sync_exported_accounts_to_github as sync_secrets
import workbuddy_checkin as checkin
from summarize_result import build_summary


class MultiAccountTests(unittest.TestCase):
    def test_runs_both_accounts_with_isolated_credentials(self):
        env = {
            "WB_ACCOUNT_1_REFRESH_TOKEN": "synthetic-token-one",
            "WB_ACCOUNT_1_DOMAIN": "www.codebuddy.cn",
            "WB_ACCOUNT_2_REFRESH_TOKEN": "synthetic-token-two",
            "WB_ACCOUNT_2_DOMAIN": "www.codebuddy.cn",
            "WB_REFRESH_TOKEN": "outer-token",
        }
        observed = []

        def fake_runner(check_only):
            observed.append((os.environ.get("WB_REFRESH_TOKEN"), check_only))
            return {
                "status": "ok",
                "action": "clicked",
                "points": 100,
                "balance": 200,
                "detail": {"checkin_http": 200},
            }

        with patch.dict(os.environ, env, clear=True):
            result = multi.run_all(runner=fake_runner)
            self.assertEqual(os.environ.get("WB_REFRESH_TOKEN"), "outer-token")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(observed, [("synthetic-token-one", False), ("synthetic-token-two", False)])
        serialized = json.dumps(result)
        self.assertNotIn("synthetic-token-one", serialized)
        self.assertNotIn("synthetic-token-two", serialized)

    def test_second_account_runs_when_first_fails(self):
        env = {
            "WB_ACCOUNT_1_REFRESH_TOKEN": "synthetic-token-one",
            "WB_ACCOUNT_2_REFRESH_TOKEN": "synthetic-token-two",
        }
        calls = []

        def fake_runner(check_only):
            calls.append(os.environ.get("WB_REFRESH_TOKEN"))
            if len(calls) == 1:
                return {"status": "error", "action": "failed", "msg": "untrusted text"}
            return {"status": "ok", "action": "skip_already_signed"}

        with patch.dict(os.environ, env, clear=True):
            result = multi.run_all(runner=fake_runner)
        self.assertEqual(calls, ["synthetic-token-one", "synthetic-token-two"])
        self.assertEqual(result["status"], "error")
        self.assertNotIn("untrusted text", json.dumps(result))

    def test_missing_credential_does_not_call_runner(self):
        calls = []
        result = multi.run_account(1, runner=lambda check_only: calls.append(True), environ={})
        self.assertEqual(result["status"], "error")
        self.assertEqual(calls, [])

    def test_workbuddy_domain_is_supported(self):
        env = {
            "WB_ACCOUNT_1_REFRESH_TOKEN": "synthetic-token-one",
            "WB_ACCOUNT_1_DOMAIN": "www.workbuddy.cn",
            "WB_ACCOUNT_2_REFRESH_TOKEN": "synthetic-token-two",
            "WB_ACCOUNT_2_DOMAIN": "www.workbuddy.cn",
        }

        def fake_runner(check_only):
            return {"status": "ok", "action": "clicked"}

        with patch.dict(os.environ, env, clear=True):
            result = multi.run_all(runner=fake_runner)
        self.assertEqual(result["status"], "ok")

    def test_multi_summary_is_allow_listed(self):
        output = build_summary({
            "status": "ok",
            "accounts": [
                {"account": 1, "status": "ok", "action": "clicked", "points": 100, "balance": 200},
                {"account": 2, "status": "ok", "action": "skip_already_signed"},
            ],
            "secret": "must-not-appear",
        })
        self.assertIn("账号 1", output)
        self.assertIn("账号 2", output)
        self.assertNotIn("must-not-appear", output)

    def test_checkin_total_credits_is_not_wallet_balance(self):
        response = {
            "data": {
                "today_checked_in": True,
                "total_credits": 6700,
                "daily_credit": 100,
            }
        }
        self.assertIsNone(checkin._extract_credit_balance(response))

    def test_wallet_balance_sums_current_resource_packages(self):
        response = {
            "code": 0,
            "data": {
                "Response": {
                    "Data": {
                        "Accounts": [
                            {
                                "CapacityType": 1,
                                "CapacityRemain": 100,
                                "CapacityRemainPrecise": "100.5",
                                "ExpiredTime": "2099-01-01 00:00:00",
                            },
                            {
                                "CapacityType": 4,
                                "CycleCapacityRemain": 500,
                                "CycleCapacityRemainPrecise": "500",
                            },
                            {"CapacityType": 1, "CapacityRemain": 0},
                            {
                                "CapacityType": 1,
                                "CapacityRemain": 50,
                                "ExpiredTime": "2000-01-01 00:00:00",
                            },
                        ]
                    }
                }
            },
        }
        self.assertEqual(checkin._extract_credit_balance(response), 600.5)

    def test_fetch_credit_balance_uses_resource_endpoint(self):
        payload = {
            "data": {
                "Response": {
                    "Data": {
                        "Accounts": [
                            {"CapacityType": 1, "CapacityRemain": 2701.41}
                        ]
                    }
                }
            }
        }
        with patch.object(checkin, "api_call", return_value=(200, {"code": 0, **payload})) as call:
            balance = checkin.fetch_credit_balance("https://www.workbuddy.cn/v2", "synthetic-token")
        self.assertEqual(balance, 2701.41)
        args = call.call_args[0]
        self.assertEqual(args[1], "/billing/meter/get-user-resource")
        self.assertEqual(args[3]["ProductCode"], "p_tcaca")

    def test_exported_account_secrets_are_validated_without_output(self):
        document = {
            "accounts": [
                {"refresh_token": "synthetic-refresh-one", "domain": "www.workbuddy.cn"},
                {"refresh_token": "synthetic-refresh-two", "domain": "www.workbuddy.cn"},
            ]
        }
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json", delete=False) as stream:
            json.dump(document, stream)
            path = stream.name
        try:
            secrets = sync_secrets.load_secrets(path)
        finally:
            os.unlink(path)
        self.assertEqual(set(secrets), {
            "WB_ACCOUNT_1_REFRESH_TOKEN", "WB_ACCOUNT_1_DOMAIN",
            "WB_ACCOUNT_2_REFRESH_TOKEN", "WB_ACCOUNT_2_DOMAIN",
        })
        self.assertEqual(secrets["WB_ACCOUNT_2_REFRESH_TOKEN"], "synthetic-refresh-two")
        self.assertEqual(secrets["WB_ACCOUNT_2_DOMAIN"], "www.workbuddy.cn")

    def test_export_rejects_encrypted_or_non_domestic_tokens(self):
        encrypted = [{"refresh_token": {"$wbEncrypted": 1, "envelope": "opaque"}}] * 2
        with self.assertRaises(ValueError):
            sync_secrets.secrets_from_document(encrypted)
        non_domestic = [
            {"refresh_token": "synthetic-refresh-one", "domain": "www.codebuddy.cn"},
            {"refresh_token": "synthetic-refresh-two", "domain": "attacker.example"},
        ]
        with self.assertRaises(ValueError):
            sync_secrets.secrets_from_document(non_domestic)

    def test_secret_writer_sends_value_via_stdin_not_arguments(self):
        completed = type("Completed", (), {"returncode": 0})()
        with patch.object(sync_secrets.subprocess, "run", return_value=completed) as run:
            sync_secrets.write_secret("owner/repo", "WB_ACCOUNT_1_REFRESH_TOKEN", "synthetic-secret")
        args, kwargs = run.call_args
        self.assertNotIn("synthetic-secret", args[0])
        self.assertEqual(kwargs["input"], b"synthetic-secret")
        self.assertIsNotNone(kwargs["stderr"])

    def test_workflow_is_scheduled_and_requires_both_accounts(self):
        workflow_path = os.path.join(
            os.path.dirname(SCRIPT_DIR), ".github", "workflows", "checkin.yml")
        with open(workflow_path, "r", encoding="utf-8") as source:
            workflow = source.read()
        self.assertIn("cron: '0 0 * * *'", workflow)
        self.assertIn("secrets.WB_ACCOUNT_1_REFRESH_TOKEN", workflow)
        self.assertIn("secrets.WB_ACCOUNT_2_REFRESH_TOKEN", workflow)
        self.assertIn("python scripts/workbuddy_checkin_multi.py", workflow)
        self.assertNotIn("pull_request_target", workflow)


if __name__ == "__main__":
    unittest.main()
