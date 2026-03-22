import json

from ..query import _err, _iso_to_mdy, _q, _status_val, read_by_query
from ..server import mcp
from ..xml_api import _xesc


@mcp.tool(name="intacct_get_customers")
async def intacct_get_customers(
    status: str = "active",
    name_contains: str = "",
    max_results: int = 200,
) -> str:
    """Get accounts receivable customers from Sage Intacct.

    Args:
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        name_contains: Optional substring match on customer name or ID.
        max_results: Maximum customers to return (default: 200).

    Returns:
        JSON with customer list including CUSTOMERID, NAME, STATUS, contact info.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        fetch_limit = None if name_contains else max_results
        records, total = await read_by_query(
            "CUSTOMER",
            query=_q(*parts),
            fields="CUSTOMERID,NAME,STATUS,DISPLAYCONTACT.PHONE1,DISPLAYCONTACT.EMAIL1,CREDITLIMIT,CURRENCY,WHENCREATED,WHENMODIFIED",
            max_items=fetch_limit,
            page_size=1000 if fetch_limit is None else 100,
        )
        if name_contains:
            nc = name_contains.lower()
            records = [r for r in records if nc in (str(r.get("NAME", "")) + str(r.get("CUSTOMERID", ""))).lower()]
            total = len(records)
            records = records[:max_results]
        return json.dumps({"customers": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_ar_invoices")
async def intacct_get_ar_invoices(
    customer_id: str = "",
    state: str = "",
    date_from: str = "",
    date_to: str = "",
    min_amount: str = "",
    max_amount: str = "",
    max_results: int = 200,
) -> str:
    """Get accounts receivable invoices from Sage Intacct.

    Args:
        customer_id: Filter by customer ID (exact match).
        state: Filter by state: "Draft", "Posted", "Paid", "Voided", or "" for all.
        date_from: Invoice date on or after (YYYY-MM-DD).
        date_to: Invoice date on or before (YYYY-MM-DD).
        min_amount: Minimum invoice total.
        max_amount: Maximum invoice total.
        max_results: Maximum invoices to return (default: 200).

    Returns:
        JSON with invoice list including RECORDNO, CUSTOMERID, TOTALAMOUNT, STATE.
    """
    try:
        parts = []
        if customer_id:
            parts.append(f"CUSTOMERID = '{_xesc(customer_id)}'")
        if state:
            parts.append(f"STATE = '{_xesc(state)}'")
        if date_from:
            parts.append(f"WHENCREATED >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            parts.append(f"WHENCREATED <= '{_iso_to_mdy(date_to)}'")
        if min_amount:
            parts.append(f"TOTALENTERED >= {min_amount}")
        if max_amount:
            parts.append(f"TOTALENTERED <= {max_amount}")
        records, total = await read_by_query(
            "ARINVOICE",
            query=_q(*parts),
            fields="RECORDNO,CUSTOMERID,CUSTOMERNAME,DOCNUMBER,TOTALENTERED,TOTALDUE,CURRENCY,STATE,WHENCREATED,WHENDUE,DESCRIPTION",
            max_items=max_results,
        )
        return json.dumps({"ar_invoices": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)
