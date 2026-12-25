"""Offline tests. Never use the real Keychain or send requests to FreshBooks."""
import asyncio
import json
from pathlib import Path
import sys
import time
from unittest import TestCase, main
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mcp_freshbooks import auth, client, server

BIZ = {"account_id": "ABC123", "id": 42, "name": "Sample Co",
       "business_uuid": "946cc001-0002-e93e-1db1-1186b2983879"}
RECORD = {"access_token": "fake-access", "refresh_token": "fake-refresh",
          "client_id": "test", "client_secret": "fake-secret", "business": BIZ,
          "expires_at": 0}
TOOLS = set("""freshbooks_whoami list_invoices get_invoice list_recurring_invoices
list_clients get_client list_expenses get_expense list_payments get_payment
list_time_entries get_time_entry list_projects get_project list_estimates get_estimate
get_profit_loss get_tax_summary get_accounts_aging get_balance_sheet get_payments_collected
list_items list_expense_categories list_taxes get_overdue_invoices get_unbilled_time
client_summary""".split())


class Tests(TestCase):
    def test_callback(self):
        end = time.monotonic() + 60
        valid = auth.REDIRECT + "?code=x&state=y"
        self.assertEqual(auth.callback(valid, "y", end), "x")
        for value in (valid.replace("localhost", "example.invalid"), valid + "&state=y",
                      valid + "&code=x", valid + "&error=x", valid + "#extra",
                      valid.replace("callback", "else"), valid.replace("https:", "http:"),
                      valid.replace("state=y", "state=z"), valid.split("&")[0]):
            with self.assertRaises(auth.SetupRequired):
                auth.callback(value, "y", end)
        with self.assertRaises(auth.SetupRequired):
            auth.callback(valid, "y", 0)

    def test_scopes(self):
        auth.check_scopes({"scope": " ".join(auth.SCOPES)})
        for value in ("user:invoices:write", "user:profile:read user:clients:write", "mcp:all:read"):
            with self.assertRaises(auth.SetupRequired):
                auth.check_scopes({"scope": value})

    def test_routes(self):
        for item in ("foo", -5, 0, True, "1/2"):
            with self.assertRaises(ValueError):
                client.route(BIZ, "clients", item)
        with self.assertRaises(ValueError):
            client.route(BIZ, "other")
        with self.assertRaises(ValueError):
            client.route(dict(BIZ, account_id="../other"), "clients")
        with self.assertRaises(ValueError):
            client.read("clients", method="POST")
        self.assertEqual(client.route(BIZ, "time_entries", 5), "/timetracking/business/42/time_entries/5")
        self.assertEqual(client.route(BIZ, "projects", 5), "/projects/business/42/project/5")

    def test_refresh(self):
        with (patch.object(auth.vault, "exclusive"), patch.object(auth.vault, "load", return_value=RECORD),
              patch.object(auth.vault, "save") as save, patch("httpx.Client.post", autospec=True) as post):
            url = auth.ORIGIN + "/auth/oauth/token"
            post.return_value = httpx.Response(200, request=httpx.Request("POST", url),
                                              json={"access_token": "new", "refresh_token": "rotated",
                                                    "expires_in": 3600, "scope": "user:profile:read"})
            record = auth.session()
            self.assertEqual(post.call_args.args[1], url)
            self.assertEqual(post.call_args.kwargs["json"]["grant_type"], "refresh_token")
            self.assertEqual(record["refresh_token"], "rotated")
            self.assertEqual(record["business"], BIZ)
            save.assert_called_once_with(record)

    def test_tools(self):
        requests = []

        def serve(request):
            requests.append(request)
            path = request.url.path
            if path.endswith("/users/me"):
                body = {"response": {"business_memberships": [
                    {"business": dict(BIZ, id=1, name="Unselected")}, {"business": BIZ}]}}
            elif "/reports/" in path:
                body = {"response": {"result": {"report": "test"}}}
            else:
                key = next((key for key, part in client.ACCOUNTING.items() if "/" + part in path),
                           "time_entries" if "time_entries" in path else "projects")
                row = {"id": 1, "client_id": 1, "billed": False, "billable": True,
                       "duration": 30, "private_link": "DO_NOT_SHOW"}
                obj = {key: [row], "page": 1, "pages": 2, "total": 2}
                if key in server.DETAILS:
                    obj[server.DETAILS[key][0]] = row
                body = {"response": {"result": obj}} if key in client.ACCOUNTING else obj
            return httpx.Response(200, json=body)

        async def check():
            tools = await server.mcp.list_tools()
            self.assertEqual({t.name for t in tools}, TOOLS)
            for t in tools:
                self.assertTrue(t.annotations.readOnlyHint)
                self.assertFalse(t.annotations.destructiveHint)
                args = {k: "2026-01-01" if k.endswith("_date") else 1
                        for k in t.inputSchema.get("required", [])}
                count = len(requests)
                result = await server.mcp.call_tool(t.name, args)
                self.assertGreater(len(requests), count)
                self.assertNotIn("DO_NOT_SHOW", result[0].text)
                obj = json.loads(result[0].text)
                if t.name == "freshbooks_whoami":
                    self.assertEqual(obj["business_name"], "Sample Co")
            count = len(requests)
            for name in ("delete_invoice", "send_invoice", "create_payment", "freshbooks_authenticate"):
                with self.assertRaises(Exception):
                    await server.mcp.call_tool(name, {})
            with self.assertRaises(Exception):
                await server.mcp.call_tool("get_client", {"client_id": -1})
            self.assertEqual(count, len(requests))

        real_client = httpx.Client
        with (patch.object(client, "session", return_value=RECORD),
              patch("httpx.Client", side_effect=lambda **kwargs: real_client(
                  transport=httpx.MockTransport(serve), **kwargs))):
            asyncio.run(check())
        for r in requests:
            self.assertEqual(r.method, "GET")
            self.assertEqual((r.url.scheme, r.url.host), ("https", "api.freshbooks.com"))
            self.assertEqual(r.headers["Authorization"], "Bearer fake-access")
            self.assertNotIn("fake-secret", str(r.url))

    def test_private_errors(self):
        with patch.object(client, "session", side_effect=ValueError("secret text")):
            msg = asyncio.run(server.freshbooks_whoami())
            self.assertNotIn("secret text", msg)


if __name__ == "__main__":
    main()
