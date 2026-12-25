"""FreshBooks GET client. No tool can pass a URL, path, method or business ID."""
import json
import re
from uuid import UUID

import httpx

from .auth import ORIGIN, businesses, session

ACCOUNTING = {
    "invoices": "invoices/invoices",
    "invoice_profiles": "invoice_profiles/invoice_profiles",
    "clients": "users/clients",
    "expenses": "expenses/expenses",
    "payments": "payments/payments",
    "estimates": "estimates/estimates",
    "items": "items/items",
    "categories": "expenses/categories",
    "taxes": "taxes/taxes",
}
ACCOUNT_REPORTS = {"taxsummary", "accounts_aging", "payments_collected"}
BUSINESS_REPORTS = {"profit_and_loss", "balance_sheet"}
FILTERS = {
    "page", "per_page", "search[display_status]", "search[customerid]",
    "search[organization_like]", "search[clientid]", "include[]",
    "start_date", "end_date", "date1", "date2", "use_ledger_entries",
    "client_id", "project_id", "billable", "billed",
}


def route(biz, resource, item_id=None):
    account, business = str(biz["account_id"]), str(biz["id"])
    if not (re.fullmatch(r"[A-Za-z0-9_-]{1,80}", account)
            and re.fullmatch(r"[1-9][0-9]{0,18}", business)):
        raise ValueError
    if item_id is not None and (type(item_id) is not int or not 0 < item_id < 2**63):
        raise ValueError
    suffix = "" if item_id is None else f"/{item_id}"
    base = f"/accounting/account/{account}/"
    if resource in ACCOUNTING:
        return base + ACCOUNTING[resource] + suffix
    if resource == "projects":
        return f"/projects/business/{business}/" + ("projects" if not suffix else "project" + suffix)
    if resource == "time_entries":
        return f"/timetracking/business/{business}/time_entries" + suffix
    if suffix:
        raise ValueError
    if resource == "me":
        return "/auth/api/v1/users/me"
    if resource in ACCOUNT_REPORTS:
        return base + "reports/accounting/" + resource
    if resource in BUSINESS_REPORTS:
        uid = UUID(str(biz["business_uuid"]))
        return f"/accounting/businesses/{uid}/reports/{resource}"
    raise ValueError


def read(resource, item_id=None, **params):
    if not params.keys() <= FILTERS:
        raise ValueError
    record = session()
    biz = record["business"]
    url = ORIGIN + route(biz, resource, item_id)
    headers = {"Authorization": "Bearer " + record["access_token"], "Accept": "application/json"}
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url, headers=headers, params=params) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes(65536):
                raw.extend(chunk)
                if len(raw) > 4_000_000:
                    raise ValueError
    obj = json.loads(raw)
    if resource == "me":
        selected = next(b for b in businesses(obj) if b["id"] == biz["id"]
                        and b["account_id"] == biz["account_id"])
        return {"business_name": selected["name"], "business_id": selected["id"],
                "mode": "read-only"}
    if resource in ACCOUNTING or resource in ACCOUNT_REPORTS:
        return obj["response"]["result"]
    return obj
