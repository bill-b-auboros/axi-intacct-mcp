# CLAUDE.md — Axi Intacct MCP Server

## Project Overview

This is a read-only MCP server that connects Claude Desktop to Sage Intacct
via the Intacct XML API. It is part of the Axi internal tools suite alongside
the companion project `axi-concur-mcp`. Follow the same patterns.

## Project Location

/Users/billbuitrago/Projects/Auboros/Axi/axi-intacct-mcp/

## Files

- `intacct_mcp.py`   — Single-file MCP server. All tools and auth logic live here.
- `requirements.txt` — Python dependencies.
- `.env.template`    — Credential template. Committed to source control.
- `.env`             — Actual credentials. Gitignored. Never commit this.
- `README.md`        — Claude Code-executable setup guide.
- `CLAUDE.md`        — This file. Project context for Claude Code.
- `docs/`            — Platform-specific install guides (macOS and Windows).

## Tech Stack

- Python 3.11+
- FastMCP (mcp>=1.0.0)      — MCP server framework
- httpx>=0.25.0              — Async HTTP client
- python-dotenv>=1.0.0       — .env loading
- pydantic>=2.0.0            — Data validation

## Intacct XML API Quick Reference

- **Base URL:** https://api.intacct.com/ia/xml/xmlgw.phtml
- **Auth:** login + getAPISession using company ID, user ID/password, and sender ID/password
- **Read patterns:** `<lookup>`, `<read>`, `<readByQuery>`, `<readMore>`
- **Error handling:** sender/auth/function errors are returned in the XML envelope and raised by `_check_result()`
- **Pagination:** `<readByQuery>` returns `resultId`, `totalcount`, and `numremaining`; `readMore` continues the result set

## Authentication

ENV vars required:
- SAGE_COMPANY_ID      — Intacct company ID
- SAGE_USER_ID         — Intacct user ID
- SAGE_USER_PASSWORD   — Intacct user password
- SAGE_SENDER_ID       — Web Services sender ID
- SAGE_SENDER_PASSWORD — Web Services sender password
- SAGE_XML_URL         — default: https://api.intacct.com/ia/xml/xmlgw.phtml

Session lifecycle: in-memory cache with 5-min safety margin. Re-requested when expired.

## Tools (20 total, all prefixed intacct_)

Schema:      intacct_get_schema
AP:          intacct_get_vendors, intacct_get_bills, intacct_get_bill_details, intacct_get_ap_payments
AR:          intacct_get_customers, intacct_get_ar_invoices
GL:          intacct_get_gl_accounts, intacct_get_journal_entries, intacct_get_trial_balance, intacct_get_budgets
Cash Mgmt:   intacct_get_bank_accounts, intacct_get_cash_transactions
Purchasing:  intacct_get_purchase_orders
Expenses:    intacct_get_expenses
Projects:    intacct_get_projects
Fixed Assets: intacct_get_fixed_assets
Dimensions:  intacct_get_dimensions
Employees:   intacct_get_employees
Universal:   intacct_query

## Reference Implementation

/Users/billbuitrago/Projects/Auboros/Axi/axi-concur-mcp/concur_mcp_concur_mcp.py

Follow all patterns in that file: token caching, retry logic, error handling,
tool docstring format, and JSON string return convention.

## Development Rules

1. All tools are async, prefixed intacct_, and return JSON strings.
2. Never add write operations. This is read-only.
3. Always check XML sender/auth/function status in every response. `_check_result()`
   already raises on sender errors, auth failures, and Intacct function errors.
4. Use `<readByQuery>` when filtering is needed and `<read>` for single-record lookups.
5. Pagination uses `readMore` with the `resultId` returned by `readByQuery`.
6. Keep `object_name`, `fields`, and `query` inputs read-safe. Do not allow raw XML
   fragments from user-controlled tool inputs.
7. Client-side filtering (name partial match) is acceptable when server-side
   filtering is not available, but document it in the tool docstring.

## Setup Instructions

See README.md for the complete step-by-step Claude Code setup guide.
The quick version:
1. python3 -m venv venv
2. venv/bin/pip install -r requirements.txt
3. cp .env.template .env && fill in credentials
4. venv/bin/python intacct_mcp.py  # smoke test
5. Add to Claude Desktop config (see README.md Step 7)
6. Restart Claude Desktop
7. Ask: "What Intacct tools do you have available?" — expect 20 tools
