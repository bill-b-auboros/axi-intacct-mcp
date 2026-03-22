import json

from ..query import _err, _iso_to_mdy, _q, read_by_query
from ..server import mcp
from ..xml_api import _xesc


@mcp.tool(name="intacct_vendor_spend_summary")
async def intacct_vendor_spend_summary(
    vendor_name: str = "",
    date_from: str = "",
    date_to: str = "",
    state: str = "",
) -> str:
    """Summarise AP bill spend and outstanding balance for one or more vendors in a period.

    Finance staff should use this instead of intacct_get_bills when they want
    a spend total rather than a list of individual bills. Vendor names do not
    need to be exact — a partial match (e.g. "Telstra") is enough.

    Args:
        vendor_name: Partial vendor name or ID to match (e.g. "Telstra"). Leave
                     blank to summarise all vendors in the period.
        date_from:   Bill date on or after (YYYY-MM-DD).
        date_to:     Bill date on or before (YYYY-MM-DD).
        state:       Filter by bill state: "Posted", "Paid", "Draft", or "" for all.

    Returns:
        JSON with per-vendor totals (bill_count, total_billed, total_outstanding)
        broken out by currency, sorted by total billed descending.
    """
    try:
        bill_parts = []
        if state:
            bill_parts.append(f"STATE = '{_xesc(state)}'")
        if date_from:
            bill_parts.append(f"WHENCREATED >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            bill_parts.append(f"WHENCREATED <= '{_iso_to_mdy(date_to)}'")

        if vendor_name:
            # Resolve all vendor IDs matching the name before querying bills.
            all_vendors, _ = await read_by_query(
                "VENDOR",
                fields="VENDORID,NAME",
                max_items=None,
                page_size=1000,
            )
            nc = vendor_name.lower()
            matching = [
                v for v in all_vendors
                if nc in (str(v.get("NAME", "")) + str(v.get("VENDORID", ""))).lower()
            ]
            if not matching:
                return json.dumps({"error": f"No vendors found matching '{vendor_name}'"})

            all_bills: list = []
            for vendor in matching:
                vid = vendor.get("VENDORID", "")
                parts = [f"VENDORID = '{_xesc(vid)}'"] + bill_parts
                records, _ = await read_by_query(
                    "APBILL",
                    query=_q(*parts),
                    fields="VENDORID,VENDORNAME,TOTALENTERED,TOTALDUE,CURRENCY,STATE",
                    max_items=None,
                    page_size=1000,
                )
                all_bills.extend(records)
        else:
            all_bills, _ = await read_by_query(
                "APBILL",
                query=_q(*bill_parts),
                fields="VENDORID,VENDORNAME,TOTALENTERED,TOTALDUE,CURRENCY,STATE",
                max_items=None,
                page_size=1000,
            )

        # Aggregate by (vendor, currency).
        summary: dict = {}
        for bill in all_bills:
            vid = str(bill.get("VENDORID", ""))
            vname = str(bill.get("VENDORNAME", ""))
            currency = str(bill.get("CURRENCY", "")) or "BASE"
            key = (vid, currency)
            if key not in summary:
                summary[key] = {
                    "vendor_id": vid,
                    "vendor_name": vname,
                    "currency": currency,
                    "bill_count": 0,
                    "total_billed": 0.0,
                    "total_outstanding": 0.0,
                }
            summary[key]["bill_count"] += 1
            try:
                summary[key]["total_billed"] += float(bill.get("TOTALENTERED") or 0)
                summary[key]["total_outstanding"] += float(bill.get("TOTALDUE") or 0)
            except (TypeError, ValueError):
                pass

        rows = sorted(summary.values(), key=lambda r: -r["total_billed"])
        for row in rows:
            row["total_billed"] = round(row["total_billed"], 2)
            row["total_outstanding"] = round(row["total_outstanding"], 2)

        return json.dumps({
            "vendor_spend_summary": rows,
            "vendor_filter": vendor_name or "all",
            "date_from": date_from,
            "date_to": date_to,
            "vendor_count": len({r["vendor_id"] for r in rows}),
            "total_bills": sum(r["bill_count"] for r in rows),
        }, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_gl_account_total")
async def intacct_gl_account_total(
    account_no: str,
    date_from: str = "",
    date_to: str = "",
) -> str:
    """Get the net GL activity total for a specific account in a date range.

    Faster and more direct than intacct_get_trial_balance when you only need
    one account. Use this for questions like:
      "What is the total spend on account 650100 in Q1 2026?"
      "What is the net movement on account 220100 for March 2026?"

    Args:
        account_no:  GL account number (exact match, e.g. "650100").
        date_from:   Start date (YYYY-MM-DD), inclusive.
        date_to:     End date (YYYY-MM-DD), inclusive.

    Returns:
        JSON with account_no, title, net_amount, entry_count, and a per-location
        breakdown for the period.
    """
    try:
        parts = [f"ACCOUNTNO = '{_xesc(account_no)}'"]
        if date_from:
            parts.append(f"ENTRY_DATE >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            parts.append(f"ENTRY_DATE <= '{_iso_to_mdy(date_to)}'")

        records, total = await read_by_query(
            "GLENTRY",
            query=_q(*parts),
            fields="ACCOUNTNO,ACCOUNTTITLE,AMOUNT,ENTRY_DATE,LOCATION,LOCATIONNAME",
            max_items=None,
            page_size=1000,
        )

        net_amount = 0.0
        by_location: dict = {}
        title = ""
        for r in records:
            if not title:
                title = str(r.get("ACCOUNTTITLE", ""))
            loc = str(r.get("LOCATION", "")) or "—"
            loc_name = str(r.get("LOCATIONNAME", "")) or loc
            try:
                amt = float(r.get("AMOUNT") or 0)
                net_amount += amt
                if loc not in by_location:
                    by_location[loc] = {"location": loc, "location_name": loc_name, "net_amount": 0.0}
                by_location[loc]["net_amount"] += amt
            except (TypeError, ValueError):
                pass

        location_rows = sorted(by_location.values(), key=lambda r: -abs(r["net_amount"]))
        for row in location_rows:
            row["net_amount"] = round(row["net_amount"], 2)

        return json.dumps({
            "account_no": account_no,
            "title": title,
            "net_amount": round(net_amount, 2),
            "entry_count": len(records),
            "date_from": date_from,
            "date_to": date_to,
            "by_location": location_rows,
        }, default=str)
    except Exception as e:
        return _err(e)
