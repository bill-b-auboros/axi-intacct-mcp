import json

from ..query import _err, _iso_to_mdy, _q, _status_val, read_by_key, read_by_query
from ..server import mcp
from ..xml_api import _xesc


@mcp.tool(name="intacct_get_vendors")
async def intacct_get_vendors(
    status: str = "active",
    name_contains: str = "",
    max_results: int = 200,
) -> str:
    """Get accounts payable vendors from Sage Intacct.

    Args:
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        name_contains: Optional substring match on vendor name or ID (client-side).
        max_results: Maximum vendors to return (default: 200).

    Returns:
        JSON with vendor list including VENDORID, NAME, STATUS, phone, email, etc.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        fetch_limit = None if name_contains else max_results
        records, total = await read_by_query(
            "VENDOR",
            query=_q(*parts),
            fields="VENDORID,NAME,STATUS,DISPLAYCONTACT.PHONE1,DISPLAYCONTACT.EMAIL1,CREDITLIMIT,CURRENCY,WHENCREATED,WHENMODIFIED",
            max_items=fetch_limit,
            page_size=1000 if fetch_limit is None else 100,
        )
        if name_contains:
            nc = name_contains.lower()
            records = [r for r in records if nc in (str(r.get("NAME", "")) + str(r.get("VENDORID", ""))).lower()]
            total = len(records)
            records = records[:max_results]
        return json.dumps({"vendors": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_bills")
async def intacct_get_bills(
    vendor_id: str = "",
    state: str = "",
    date_from: str = "",
    date_to: str = "",
    min_amount: str = "",
    max_amount: str = "",
    max_results: int = 200,
) -> str:
    """Get accounts payable bills (vendor invoices) from Sage Intacct.

    Args:
        vendor_id: Filter by vendor ID (exact match).
        state: Filter by state: "Posted", "Draft", "Paid", "Voided", or "" for all.
        date_from: Bill date on or after (YYYY-MM-DD).
        date_to: Bill date on or before (YYYY-MM-DD).
        min_amount: Minimum total amount.
        max_amount: Maximum total amount.
        max_results: Maximum bills to return (default: 200).

    Returns:
        JSON with bill list including RECORDNO, VENDORID, TOTALAMOUNT, STATE, dates.
    """
    try:
        parts = []
        if vendor_id:
            parts.append(f"VENDORID = '{_xesc(vendor_id)}'")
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
            "APBILL",
            query=_q(*parts),
            fields="RECORDNO,VENDORID,VENDORNAME,DOCNUMBER,TOTALENTERED,TOTALDUE,CURRENCY,STATE,WHENCREATED,WHENDUE,DESCRIPTION",
            max_items=max_results,
        )
        return json.dumps({"bills": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_bill_details")
async def intacct_get_bill_details(record_no: str) -> str:
    """Get full details of a specific AP bill including all line items.

    Args:
        record_no: Bill record number (RECORDNO from intacct_get_bills).

    Returns:
        JSON with bill header fields and APBILLITEM line items.
    """
    try:
        bill = await read_by_key("APBILL", record_no)
        if not bill:
            return json.dumps({"error": f"Bill {record_no} not found"})
        lines, _ = await read_by_query(
            "APBILLITEM",
            query=f"RECORDKEY = '{record_no}'",
            fields="*",
            max_items=500,
        )
        return json.dumps({"bill": bill, "line_items": lines}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_ap_payments")
async def intacct_get_ap_payments(
    vendor_id: str = "",
    state: str = "",
    date_from: str = "",
    date_to: str = "",
    max_results: int = 200,
) -> str:
    """Get accounts payable payments from Sage Intacct.

    Args:
        vendor_id: Filter by vendor ID.
        state: Filter by state: "Draft", "Posted", "Void", or "" for all.
        date_from: Payment date on or after (YYYY-MM-DD).
        date_to: Payment date on or before (YYYY-MM-DD).
        max_results: Maximum payments to return (default: 200).

    Returns:
        JSON with payment records including amount, vendor, date, bank account.
    """
    try:
        parts = []
        if vendor_id:
            parts.append(f"VENDORID = '{_xesc(vendor_id)}'")
        if state:
            parts.append(f"STATE = '{_xesc(state)}'")
        if date_from:
            parts.append(f"WHENPAID >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            parts.append(f"WHENPAID <= '{_iso_to_mdy(date_to)}'")
        records, total = await read_by_query(
            "APPAYMENT",
            query=_q(*parts),
            fields="RECORDNO,VENDORID,VENDORNAME,PAYMENTAMOUNT,CURRENCY,STATE,WHENPAID,DOCNUMBER",
            max_items=max_results,
        )
        return json.dumps({"ap_payments": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)
