import json
from typing import Optional

from ..query import _err, _iso_to_mdy, _q, _status_val, read_by_query
from ..server import mcp
from ..xml_api import _xesc


def _match_account_type(record: dict, account_type: str) -> bool:
    return str(record.get("ACCOUNTTYPE", "")).strip().lower() == account_type.strip().lower()


@mcp.tool(name="intacct_get_gl_accounts")
async def intacct_get_gl_accounts(
    account_type: str = "",
    status: str = "active",
    max_results: int = 500,
) -> str:
    """Get general ledger accounts (chart of accounts) from Sage Intacct.

    Args:
        account_type: Filter by type (e.g. "balancesheet", "incomestatement"), or "" for all.
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        max_results: Maximum accounts to return (default: 500).

    Returns:
        JSON with GL accounts including ACCOUNTNO, TITLE, ACCOUNTTYPE, NORMALBALANCE.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        fetch_limit = None if account_type else max_results
        records, total = await read_by_query(
            "GLACCOUNT",
            query=_q(*parts),
            fields="ACCOUNTNO,TITLE,ACCOUNTTYPE,NORMALBALANCE,STATUS,WHENCREATED",
            max_items=fetch_limit,
            page_size=1000 if fetch_limit is None else 100,
        )
        if account_type:
            records = [record for record in records if _match_account_type(record, account_type)]
            total = len(records)
            records = records[:max_results]
        return json.dumps({"gl_accounts": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_journal_entries")
async def intacct_get_journal_entries(
    journal_symbol: str = "",
    date_from: str = "",
    date_to: str = "",
    account_no: str = "",
    description_contains: str = "",
    max_results: int = 200,
) -> str:
    """Get general ledger journal entries from Sage Intacct.

    When account_no is provided, queries GLENTRY (individual lines).
    Otherwise queries GLBATCH (journal entry batches/headers).

    Args:
        journal_symbol: Filter by journal symbol (e.g. "GJ", "APJ", "ARJ").
        date_from: Journal date on or after (YYYY-MM-DD).
        date_to: Journal date on or before (YYYY-MM-DD).
        account_no: Filter by GL account number (switches to GLENTRY query).
        description_contains: Substring match on description (client-side).
        max_results: Maximum records to return (default: 200).

    Returns:
        JSON with journal batches or entry lines depending on filters.
    """
    try:
        if account_no:
            parts = [f"ACCOUNTNO = '{_xesc(account_no)}'"]
            if date_from:
                parts.append(f"ENTRY_DATE >= '{_iso_to_mdy(date_from)}'")
            if date_to:
                parts.append(f"ENTRY_DATE <= '{_iso_to_mdy(date_to)}'")
            records, total = await read_by_query(
                "GLENTRY",
                query=_q(*parts),
                fields="RECORDNO,BATCHNO,ACCOUNTNO,ACCOUNTTITLE,AMOUNT,TRX_AMOUNT,ENTRY_DATE,DESCRIPTION,LOCATION,LOCATIONNAME",
                max_items=max_results,
            )
        else:
            parts = []
            if journal_symbol:
                parts.append(f"JOURNAL = '{_xesc(journal_symbol)}'")
            if date_from:
                parts.append(f"BATCH_DATE >= '{_iso_to_mdy(date_from)}'")
            if date_to:
                parts.append(f"BATCH_DATE <= '{_iso_to_mdy(date_to)}'")
            records, total = await read_by_query(
                "GLBATCH",
                query=_q(*parts),
                fields="RECORDNO,BATCHNO,JOURNAL,BATCH_DATE,BATCH_TITLE,STATE",
                max_items=max_results,
            )

        if description_contains:
            dc = description_contains.lower()
            key = "DESCRIPTION" if account_no else "BATCH_TITLE"
            records = [r for r in records if dc in str(r.get(key, "")).lower()]

        return json.dumps({"journal_entries": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_trial_balance")
async def intacct_get_trial_balance(
    period_start: str,
    period_end: str,
    account_type: str = "",
) -> str:
    """Get a trial balance — GL entry totals aggregated by account for a period.

    Pulls all GLENTRY records in the date range and aggregates debits/credits
    by account. Accounts with no activity in the period will not appear.

    Args:
        period_start: Start of the period (YYYY-MM-DD), inclusive.
        period_end: End of the period (YYYY-MM-DD), inclusive.
        account_type: Filter by account type if needed, or "" for all.

    Returns:
        JSON with account balances: account_no, title, total_debits, total_credits, net_balance.
    """
    try:
        allowed_accounts: Optional[set[str]] = None
        if account_type:
            account_records, _ = await read_by_query(
                "GLACCOUNT",
                fields="ACCOUNTNO,ACCOUNTTYPE",
                max_items=None,
                page_size=1000,
            )
            allowed_accounts = {
                str(r.get("ACCOUNTNO", ""))
                for r in account_records
                if str(r.get("ACCOUNTNO", "")).strip() and _match_account_type(r, account_type)
            }
            if not allowed_accounts:
                return json.dumps({
                    "trial_balance": [],
                    "period_start": period_start,
                    "period_end": period_end,
                    "account_type": account_type,
                    "account_count": 0,
                    "gl_entry_count": 0,
                }, default=str)

        records, total = await read_by_query(
            "GLENTRY",
            query=_q(
                f"ENTRY_DATE >= '{_iso_to_mdy(period_start)}'",
                f"ENTRY_DATE <= '{_iso_to_mdy(period_end)}'",
            ),
            fields="ACCOUNTNO,ACCOUNTTITLE,AMOUNT,TRX_AMOUNT",
            max_items=None,
            page_size=1000,
        )
        balances: dict = {}
        included_entry_count = 0
        for record in records:
            acct = str(record.get("ACCOUNTNO", ""))
            if allowed_accounts is not None and acct not in allowed_accounts:
                continue
            title = str(record.get("ACCOUNTTITLE", ""))
            if acct not in balances:
                balances[acct] = {"account_no": acct, "title": title, "net_amount": 0.0}
            try:
                balances[acct]["net_amount"] += float(record.get("AMOUNT") or 0)
                included_entry_count += 1
            except (TypeError, ValueError):
                pass

        result_list = []
        for value in sorted(balances.values(), key=lambda item: item["account_no"]):
            value["net_amount"] = round(value["net_amount"], 2)
            result_list.append(value)

        return json.dumps({
            "trial_balance": result_list,
            "period_start": period_start,
            "period_end": period_end,
            "account_type": account_type,
            "account_count": len(result_list),
            "gl_entry_count": included_entry_count if allowed_accounts is not None else total,
        }, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_budgets")
async def intacct_get_budgets(
    budget_id: str = "",
    max_results: int = 100,
) -> str:
    """Get GL budgets from Sage Intacct.

    Args:
        budget_id: Filter by specific budget ID, or "" for all.
        max_results: Maximum budgets to return (default: 100).

    Returns:
        JSON with budget records.
    """
    try:
        parts = []
        if budget_id:
            parts.append(f"BUDGETID = '{_xesc(budget_id)}'")
        records, total = await read_by_query(
            "GLBUDGET",
            query=_q(*parts),
            fields="BUDGETID,DESCRIPTION,STATUS,CURRENCY,STARTDATE,ENDDATE",
            max_items=max_results,
        )
        return json.dumps({"budgets": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)
