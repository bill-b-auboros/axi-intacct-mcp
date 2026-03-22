"""
Sage Intacct MCP Server for Claude Desktop
Uses the Intacct XML API for authentication and data access.
Works with sender ID/password + user ID/password credentials.

Setup:
1. pip install -r requirements.txt
2. Create .env file with Intacct credentials (see .env.template)
3. Add to Claude Desktop config (see README.md)
"""

from axi_intacct_mcp.app import main
from axi_intacct_mcp.config import (
    SAGE_COMPANY_ID,
    SAGE_SENDER_ID,
    SAGE_SENDER_PASSWORD,
    SAGE_USER_ID,
    SAGE_USER_PASSWORD,
    SAGE_XML_URL,
)
from axi_intacct_mcp.query import (
    _data_records,
    _elem_to_val,
    _err,
    _iso_to_mdy,
    _q,
    _status_val,
    read_by_key,
    read_by_query,
)
from axi_intacct_mcp.server import mcp
from axi_intacct_mcp.tools.ap import (
    intacct_get_ap_payments,
    intacct_get_bill_details,
    intacct_get_bills,
    intacct_get_vendors,
)
from axi_intacct_mcp.tools.ar import intacct_get_ar_invoices, intacct_get_customers
from axi_intacct_mcp.tools.gl import (
    intacct_get_budgets,
    intacct_get_gl_accounts,
    intacct_get_journal_entries,
    intacct_get_trial_balance,
)
from axi_intacct_mcp.tools.misc import (
    intacct_get_bank_accounts,
    intacct_get_cash_transactions,
    intacct_get_dimensions,
    intacct_get_employees,
    intacct_get_expenses,
    intacct_get_fixed_assets,
    intacct_get_projects,
    intacct_get_purchase_orders,
    intacct_query,
)
from axi_intacct_mcp.tools.schema import intacct_get_schema
from axi_intacct_mcp.tools.summary import (
    intacct_gl_account_total,
    intacct_vendor_spend_summary,
)
from axi_intacct_mcp.xml_api import (
    _build_request_xml,
    _check_result,
    _get_http_client,
    _login_auth_xml,
    _session_auth_xml,
    _validate_fields,
    _validate_object_name,
    _validate_query_text,
    _xesc,
    get_session_id,
    intacct_xml_request,
)


if __name__ == "__main__":
    raise SystemExit(main())
