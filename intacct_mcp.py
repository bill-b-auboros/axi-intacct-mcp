"""
Sage Intacct MCP Server for Claude Desktop
Uses the Intacct XML API for authentication and data access.
Works with sender ID/password + user ID/password credentials.

Setup:
1. pip install -r requirements.txt
2. Create .env file with Intacct credentials (see .env.template)
3. Add to Claude Desktop config (see README.md)
"""

import os
import json
import asyncio
import re
import uuid
import httpx
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Any, Optional
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

# ============================================================================
# CONFIGURATION
# ============================================================================

SAGE_COMPANY_ID      = os.getenv("SAGE_COMPANY_ID")
SAGE_USER_ID         = os.getenv("SAGE_USER_ID")
SAGE_USER_PASSWORD   = os.getenv("SAGE_USER_PASSWORD")
SAGE_SENDER_ID       = os.getenv("SAGE_SENDER_ID")
SAGE_SENDER_PASSWORD = os.getenv("SAGE_SENDER_PASSWORD")
SAGE_XML_URL         = os.getenv("SAGE_XML_URL", "https://api.intacct.com/ia/xml/xmlgw.phtml")

# Session cache — sessions expire in 6 hours; refresh 5 min early
_session_cache: dict = {"session_id": None, "expires_at": None}

# Shared HTTP client (lazy init)
_http_client: Optional[httpx.AsyncClient] = None

# XML read helpers only accept simple object names and field paths.
_SAFE_OBJECT_RE = re.compile(r"^[A-Z0-9_]+$")
_SAFE_FIELD_RE = re.compile(r"^[A-Z0-9_.*, ]+$", re.IGNORECASE)

# MCP server
mcp = FastMCP("intacct_mcp")


# ============================================================================
# SHARED HTTP CLIENT
# ============================================================================

def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=60.0,
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=3),
        )
    return _http_client


# ============================================================================
# XML HELPERS
# ============================================================================

def _xesc(s: str) -> str:
    """Escape XML special characters in field values."""
    if not s:
        return ""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _validate_object_name(name: str) -> str:
    cleaned = (name or "").strip().upper()
    if not cleaned or not _SAFE_OBJECT_RE.fullmatch(cleaned):
        raise ValueError("Invalid Intacct object name")
    return cleaned


def _validate_fields(fields: str) -> str:
    cleaned = (fields or "*").strip()
    if not cleaned or not _SAFE_FIELD_RE.fullmatch(cleaned):
        raise ValueError("Invalid Intacct field list")
    return cleaned


def _validate_query_text(query: str) -> str:
    # Prevent breaking out of the CDATA wrapper used for readByQuery.
    if "]]>" in query:
        raise ValueError("Invalid Intacct query text")
    return query


def _build_request_xml(auth_xml: str, function_xml: str) -> str:
    ctrl_id = str(uuid.uuid4())
    func_id = str(uuid.uuid4())
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<request>"
        "<control>"
        f"<senderid>{_xesc(SAGE_SENDER_ID)}</senderid>"
        f"<password>{_xesc(SAGE_SENDER_PASSWORD)}</password>"
        f"<controlid>{ctrl_id}</controlid>"
        "<uniqueid>false</uniqueid>"
        "<dtdversion>3.0</dtdversion>"
        "<includewhitespace>false</includewhitespace>"
        "</control>"
        "<operation>"
        f"{auth_xml}"
        "<content>"
        f'<function controlid="{func_id}">'
        f"{function_xml}"
        "</function>"
        "</content>"
        "</operation>"
        "</request>"
    )


def _login_auth_xml() -> str:
    return (
        "<authentication>"
        "<login>"
        f"<userid>{_xesc(SAGE_USER_ID)}</userid>"
        f"<companyid>{_xesc(SAGE_COMPANY_ID)}</companyid>"
        f"<password>{_xesc(SAGE_USER_PASSWORD)}</password>"
        "</login>"
        "</authentication>"
    )


def _session_auth_xml(session_id: str) -> str:
    return f"<authentication><sessionid>{session_id}</sessionid></authentication>"


def _check_result(root: ET.Element, retry_available: bool = True) -> ET.Element:
    """Parse Intacct XML response, raise on any error. Returns <result> element."""
    if root.findtext("control/status") != "success":
        err = root.findtext("errormessage/error/description2") or "Sender error"
        raise ValueError(f"Intacct sender error: {err}")

    auth_status = root.findtext("operation/authentication/status")
    if auth_status != "success":
        raise _SessionExpiredError("Session invalid")

    result = root.find("operation/result")
    if result is None:
        raise ValueError("No result element in response")

    if result.findtext("status") != "success":
        description = (
            result.findtext("errormessage/error/description2")
            or result.findtext("errormessage/error/description")
            or "Unknown error"
        )
        err_no = result.findtext("errormessage/error/errorno") or ""
        raise ValueError(f"Intacct error [{err_no}]: {description}")

    return result


class _SessionExpiredError(Exception):
    pass


# ============================================================================
# AUTHENTICATION
# ============================================================================

async def get_session_id() -> str:
    """Get a valid Intacct session ID, refreshing if expired."""
    global _session_cache
    if _session_cache["session_id"] and _session_cache["expires_at"]:
        if datetime.now() < _session_cache["expires_at"] - timedelta(minutes=5):
            return _session_cache["session_id"]

    payload = _build_request_xml(_login_auth_xml(), "<getAPISession/>")
    client = _get_http_client()
    resp = await client.post(
        SAGE_XML_URL,
        content=payload.encode("utf-8"),
        headers={"Content-Type": "application/xml"},
    )
    resp.raise_for_status()
    root = ET.fromstring(resp.text)

    if root.findtext("control/status") != "success":
        err = root.findtext("errormessage/error/description2") or "Auth failed"
        raise ValueError(f"Intacct auth error: {err}")
    if root.findtext("operation/authentication/status") != "success":
        raise ValueError("Intacct login failed — check SAGE_USER_ID / SAGE_USER_PASSWORD")

    session_id = root.findtext("operation/result/data/api/sessionid")
    if not session_id:
        raise ValueError("getAPISession succeeded but no sessionid in response")

    _session_cache["session_id"] = session_id
    _session_cache["expires_at"] = datetime.now() + timedelta(hours=6)
    return session_id


# ============================================================================
# CORE XML REQUEST WITH RETRY
# ============================================================================

async def intacct_xml_request(function_xml: str, _retry: bool = True) -> ET.Element:
    """Send a function to the Intacct XML API. Returns the <result> element."""
    session_id = await get_session_id()
    payload = _build_request_xml(_session_auth_xml(session_id), function_xml)
    client = _get_http_client()

    for attempt in range(3):
        try:
            resp = await client.post(
                SAGE_XML_URL,
                content=payload.encode("utf-8"),
                headers={"Content-Type": "application/xml"},
            )
            resp.raise_for_status()
            break
        except httpx.TimeoutException:
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
                continue
            raise

    root = ET.fromstring(resp.text)

    try:
        return _check_result(root)
    except _SessionExpiredError:
        if _retry:
            _session_cache["session_id"] = None
            _session_cache["expires_at"] = None
            return await intacct_xml_request(function_xml, _retry=False)
        raise ValueError("Intacct session expired and re-auth failed")


# ============================================================================
# XML → DICT CONVERSION
# ============================================================================

def _elem_to_val(elem: ET.Element) -> Any:
    """Recursively convert XML element to Python value."""
    if len(elem) == 0:
        return (elem.text or "").strip()
    result: dict = {}
    for child in elem:
        tag = child.tag
        val = _elem_to_val(child)
        if tag in result:
            existing = result[tag]
            if not isinstance(existing, list):
                result[tag] = [existing]
            result[tag].append(val)
        else:
            result[tag] = val
    return result


def _data_records(data_elem: ET.Element) -> list:
    return [_elem_to_val(child) for child in data_elem]


# ============================================================================
# QUERY HELPERS
# ============================================================================

async def read_by_query(
    obj: str,
    query: str = "",
    fields: str = "*",
    max_items: Optional[int] = 500,
    page_size: int = 100,
    extra_xml: str = "",
) -> tuple[list, int]:
    """Run readByQuery against an Intacct object. Returns (records, total_count)."""
    safe_obj = _validate_object_name(obj)
    safe_fields = _validate_fields(fields)
    safe_query = _validate_query_text(query)
    unlimited = max_items is None
    effective_page = min(page_size, max_items, 1000) if max_items is not None else min(page_size, 1000)
    # Wrap query in CDATA so SQL operators and quotes are not XML-escaped
    cdata_query = f"<![CDATA[{safe_query}]]>" if safe_query else ""
    func = (
        "<readByQuery>"
        f"<object>{safe_obj}</object>"
        f"<query>{cdata_query}</query>"
        f"<fields>{safe_fields}</fields>"
        f"<pagesize>{effective_page}</pagesize>"
        f"{extra_xml}"
        "</readByQuery>"
    )
    result = await intacct_xml_request(func)
    data_elem = result.find("data")
    if data_elem is None:
        return [], 0

    total = int(data_elem.get("totalcount", 0))
    num_remaining = int(data_elem.get("numremaining", 0))
    result_id = data_elem.get("resultId", "")
    records = _data_records(data_elem)

    while num_remaining > 0 and result_id and (unlimited or len(records) < max_items):
        more = await intacct_xml_request(
            f"<readMore><resultId>{result_id}</resultId></readMore>"
        )
        more_data = more.find("data")
        if more_data is None:
            break
        records.extend(_data_records(more_data))
        num_remaining = int(more_data.get("numremaining", 0))
        result_id = more_data.get("resultId", "")

    if unlimited:
        return records, total
    return records[:max_items], total


async def read_by_key(obj: str, key: str, fields: str = "*") -> Optional[dict]:
    """Read a single record by its numeric key."""
    safe_obj = _validate_object_name(obj)
    safe_fields = _validate_fields(fields)
    func = (
        "<read>"
        f"<object>{safe_obj}</object>"
        f"<keys>{_xesc(key)}</keys>"
        f"<fields>{safe_fields}</fields>"
        "</read>"
    )
    result = await intacct_xml_request(func)
    data_elem = result.find("data")
    if data_elem is None or len(data_elem) == 0:
        return None
    return _elem_to_val(data_elem[0])


def _q(*conditions: str) -> str:
    """Join non-empty SQL-like conditions with AND."""
    parts = [c.strip() for c in conditions if c and c.strip()]
    return " AND ".join(parts)


def _iso_to_mdy(date_str: str) -> str:
    """Convert YYYY-MM-DD to MM/DD/YYYY for Intacct date fields like ENTRY_DATE, BATCH_DATE."""
    if date_str and len(date_str) == 10 and date_str[4] == "-":
        y, m, d = date_str.split("-")
        return f"{m}/{d}/{y}"
    return date_str  # pass through unchanged if already in another format


def _status_val(status: str) -> str:
    """Map human-readable status to Intacct internal filter value.

    Intacct readByQuery filters use 'T' for active and 'F' for inactive,
    even though the API returns 'active'/'inactive' in result data.
    """
    return {"active": "T", "inactive": "F"}.get(status.lower(), status)


def _err(e: Exception) -> str:
    return json.dumps({"error": str(e)})


# ============================================================================
# TOOLS — SCHEMA
# ============================================================================

@mcp.tool(name="intacct_get_schema")
async def intacct_get_schema(object_name: str) -> str:
    """Get the field schema for any Intacct XML API object.

    Use this when you are unsure what fields an object has, or to discover
    available object names. Returns field names, types, and labels.

    Common XML API object names:
      AP: VENDOR, APBILL, APBILLITEM, APPAYMENT
      AR: CUSTOMER, ARINVOICE, ARINVOICEITEM, ARPAYMENT
      GL: GLACCOUNT, GLBATCH, GLENTRY, GLBUDGET
      Cash: CHECKINGACCOUNT, SAVINGSACCOUNT, CREDITCARDACCOUNT
      Other: EMPLOYEE, DEPARTMENT, LOCATION, CLASS, PROJECT, ITEM

    Args:
        object_name: XML API object name in uppercase (e.g. VENDOR, APBILL).

    Returns:
        JSON with field definitions (name, type, label, required).
    """
    try:
        func = f"<lookup><object>{_xesc(object_name.upper())}</object></lookup>"
        result = await intacct_xml_request(func)
        fields = []
        for f in result.iter("Field"):
            fields.append({
                "name":     f.findtext("ID") or f.findtext("Name") or "",
                "type":     f.findtext("DATATYPE") or f.findtext("Type") or "",
                "label":    f.findtext("LABEL") or f.findtext("Label") or "",
                "required": f.findtext("REQUIRED") or f.findtext("Required") or "",
            })
        if not fields:
            raw = ET.tostring(result, encoding="unicode")
            return json.dumps({"raw": raw[:4000]})
        return json.dumps({"object": object_name.upper(), "fields": fields, "count": len(fields)})
    except Exception as e:
        return _err(e)


# ============================================================================
# TOOLS — AP
# ============================================================================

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


# ============================================================================
# TOOLS — AR
# ============================================================================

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


# ============================================================================
# TOOLS — GL
# ============================================================================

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
        if account_type:
            parts.append(f"ACCOUNTTYPE = '{_xesc(account_type)}'")
        records, total = await read_by_query(
            "GLACCOUNT",
            query=_q(*parts),
            fields="ACCOUNTNO,TITLE,ACCOUNTTYPE,NORMALBALANCE,STATUS,WHENCREATED",
            max_items=max_results,
        )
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
                query=f"ACCOUNTTYPE = '{_xesc(account_type)}'",
                fields="ACCOUNTNO",
                max_items=None,
                page_size=1000,
            )
            allowed_accounts = {
                str(r.get("ACCOUNTNO", ""))
                for r in account_records
                if str(r.get("ACCOUNTNO", "")).strip()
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

        parts = [
            f"ENTRY_DATE >= '{_iso_to_mdy(period_start)}'",
            f"ENTRY_DATE <= '{_iso_to_mdy(period_end)}'",
        ]
        records, total = await read_by_query(
            "GLENTRY",
            query=_q(*parts),
            fields="ACCOUNTNO,ACCOUNTTITLE,AMOUNT,TRX_AMOUNT",
            max_items=None,
            page_size=1000,
        )
        # AMOUNT is a signed net amount per entry (positive = debit side, negative = credit side)
        balances: dict = {}
        included_entry_count = 0
        for r in records:
            acct = str(r.get("ACCOUNTNO", ""))
            if allowed_accounts is not None and acct not in allowed_accounts:
                continue
            title = str(r.get("ACCOUNTTITLE", ""))
            if acct not in balances:
                balances[acct] = {"account_no": acct, "title": title, "net_amount": 0.0}
            try:
                balances[acct]["net_amount"] += float(r.get("AMOUNT") or 0)
                included_entry_count += 1
            except (ValueError, TypeError):
                pass

        result_list = []
        for v in sorted(balances.values(), key=lambda x: x["account_no"]):
            v["net_amount"] = round(v["net_amount"], 2)
            result_list.append(v)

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


# ============================================================================
# TOOLS — CASH MANAGEMENT
# ============================================================================

@mcp.tool(name="intacct_get_bank_accounts")
async def intacct_get_bank_accounts(
    account_type: str = "all",
    status: str = "active",
    max_results: int = 100,
) -> str:
    """Get bank and cash accounts from Cash Management.

    Args:
        account_type: "checking", "savings", "creditcard", or "all" (default: "all").
        status: "active", "inactive", or "all" (default: "active").
        max_results: Maximum accounts per type to return.

    Returns:
        JSON with bank account records grouped by type.
    """
    try:
        type_map = {
            "checking":   "CHECKINGACCOUNT",
            "savings":    "SAVINGSACCOUNT",
            "creditcard": "CREDITCARDACCOUNT",
        }
        types_to_query = (
            list(type_map.items())
            if account_type.lower() == "all"
            else [(account_type.lower(), type_map.get(account_type.lower(), "CHECKINGACCOUNT"))]
        )
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        results = {}
        for type_name, obj_name in types_to_query:
            try:
                records, _ = await read_by_query(
                    obj_name,
                    query=_q(*parts),
                    fields="BANKACCOUNTID,BANKNAME,ACCOUNTNO,STATUS,CURRENCY,CURRENTBALANCE,GLACCTNO",
                    max_items=max_results,
                )
                if records:
                    results[type_name] = records
            except Exception:
                pass
        return json.dumps({"bank_accounts": results, "returned": sum(len(v) for v in results.values())}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_cash_transactions")
async def intacct_get_cash_transactions(
    bank_account_id: str = "",
    date_from: str = "",
    date_to: str = "",
    max_results: int = 200,
) -> str:
    """Get cash management other-receipt transactions from Sage Intacct.

    Args:
        bank_account_id: Filter by bank account ID.
        date_from: Transaction date on or after (YYYY-MM-DD).
        date_to: Transaction date on or before (YYYY-MM-DD).
        max_results: Maximum transactions to return (default: 200).

    Returns:
        JSON with cash transaction records.
    """
    try:
        parts = []
        if bank_account_id:
            parts.append(f"BANKACCOUNTID = '{_xesc(bank_account_id)}'")
        if date_from:
            parts.append(f"WHENCREATED >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            parts.append(f"WHENCREATED <= '{_iso_to_mdy(date_to)}'")
        records, total = await read_by_query(
            "OTHERRECEIPTS",
            query=_q(*parts),
            fields="RECORDNO,BANKACCOUNTID,TOTALAMOUNT,CURRENCY,WHENCREATED,DESCRIPTION,STATE",
            max_items=max_results,
        )
        return json.dumps({"cash_transactions": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


# ============================================================================
# TOOLS — PURCHASING / EXPENSES / PROJECTS / FIXED ASSETS
# ============================================================================

@mcp.tool(name="intacct_get_purchase_orders")
async def intacct_get_purchase_orders(
    vendor_id: str = "",
    state: str = "",
    date_from: str = "",
    date_to: str = "",
    max_results: int = 200,
) -> str:
    """Get purchase orders from Sage Intacct Purchasing.

    Args:
        vendor_id: Filter by vendor ID.
        state: Filter by document state, or "" for all.
        date_from: Document date on or after (YYYY-MM-DD).
        date_to: Document date on or before (YYYY-MM-DD).
        max_results: Maximum records to return (default: 200).

    Returns:
        JSON with purchase order records.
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
        records, total = await read_by_query(
            "PODOCUMENT",
            query=_q(*parts),
            fields="RECORDNO,DOCID,VENDORID,VENDORNAME,TOTALAMOUNT,CURRENCY,STATE,WHENCREATED,DESCRIPTION",
            max_items=max_results,
            extra_xml="<docparid>Purchase Order</docparid>",
        )
        return json.dumps({"purchase_orders": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_expenses")
async def intacct_get_expenses(
    employee_id: str = "",
    state: str = "",
    date_from: str = "",
    date_to: str = "",
    max_results: int = 200,
) -> str:
    """Get employee expense reports from Sage Intacct Time & Expenses.

    Args:
        employee_id: Filter by employee ID.
        state: Filter by state (e.g. "Draft", "Submitted", "Approved", "Paid").
        date_from: Report creation date on or after (YYYY-MM-DD).
        date_to: Report creation date on or before (YYYY-MM-DD).
        max_results: Maximum records to return (default: 200).

    Returns:
        JSON with expense report records.
    """
    try:
        parts = []
        if employee_id:
            parts.append(f"EMPLOYEEID = '{_xesc(employee_id)}'")
        if state:
            parts.append(f"STATE = '{_xesc(state)}'")
        if date_from:
            parts.append(f"WHENCREATED >= '{_iso_to_mdy(date_from)}'")
        if date_to:
            parts.append(f"WHENCREATED <= '{_iso_to_mdy(date_to)}'")
        records, total = await read_by_query(
            "EEREPORT",
            query=_q(*parts),
            fields="RECORDNO,EMPLOYEEID,EMPLOYEENAME,TOTALAMOUNT,CURRENCY,STATE,WHENCREATED,DESCRIPTION",
            max_items=max_results,
        )
        return json.dumps({"expense_reports": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_projects")
async def intacct_get_projects(
    status: str = "active",
    customer_id: str = "",
    max_results: int = 200,
) -> str:
    """Get projects from Sage Intacct Project Resource Management.

    Args:
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        customer_id: Filter by associated customer ID.
        max_results: Maximum projects to return (default: 200).

    Returns:
        JSON with project records including PROJECTID, NAME, STATUS, CUSTOMERID.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        if customer_id:
            parts.append(f"CUSTOMERID = '{_xesc(customer_id)}'")
        records, total = await read_by_query(
            "PROJECT",
            query=_q(*parts),
            fields="PROJECTID,NAME,STATUS,CUSTOMERID,CUSTOMERNAME,PROJECTCATEGORY,CURRENCY,BEGINDATE,ENDDATE,DESCRIPTION",
            max_items=max_results,
        )
        return json.dumps({"projects": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_fixed_assets")
async def intacct_get_fixed_assets(
    asset_type: str = "",
    location_id: str = "",
    department_id: str = "",
    status: str = "active",
    max_results: int = 200,
) -> str:
    """Get fixed assets from Sage Intacct Fixed Assets module.

    Args:
        asset_type: Filter by asset type (e.g. "Equipment", "Vehicle").
        location_id: Filter by location ID.
        department_id: Filter by department ID.
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        max_results: Maximum assets to return (default: 200).

    Returns:
        JSON with fixed asset records including ASSETID, ASSETNO, cost, net book value.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        if asset_type:
            parts.append(f"ASSETTYPE = '{_xesc(asset_type)}'")
        if location_id:
            parts.append(f"LOCATIONID = '{_xesc(location_id)}'")
        if department_id:
            parts.append(f"DEPARTMENTID = '{_xesc(department_id)}'")
        records, total = await read_by_query(
            "ASSET",
            query=_q(*parts),
            fields="ASSETID,ASSETNO,DESCRIPTION,ASSETTYPE,STATUS,LOCATIONID,DEPARTMENTID,ACQUISITIONDATE,ACQUIREDCOST,NETBOOKVALUE",
            max_items=max_results,
        )
        return json.dumps({"fixed_assets": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


# ============================================================================
# TOOLS — DIMENSIONS / EMPLOYEES
# ============================================================================

@mcp.tool(name="intacct_get_dimensions")
async def intacct_get_dimensions(
    dimension_type: str = "department",
    status: str = "active",
    max_results: int = 500,
) -> str:
    """Get dimension values from Sage Intacct.

    Supported types and their XML objects:
      department → DEPARTMENT
      location   → LOCATION
      class      → CLASS
      project    → PROJECT
      item       → ITEM
      warehouse  → WAREHOUSE
      territory  → TERRITORY
      costtype   → COSTTYPE

    Args:
        dimension_type: Dimension type to retrieve (default: "department").
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        max_results: Maximum records to return (default: 500).

    Returns:
        JSON with dimension records.
    """
    obj_map = {
        "department": "DEPARTMENT",
        "location":   "LOCATION",
        "class":      "CLASS",
        "project":    "PROJECT",
        "item":       "ITEM",
        "warehouse":  "WAREHOUSE",
        "territory":  "TERRITORY",
        "costtype":   "COSTTYPE",
    }
    try:
        obj_name = obj_map.get(dimension_type.lower(), dimension_type.upper())
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        records, total = await read_by_query(
            obj_name,
            query=_q(*parts),
            fields="*",
            max_items=max_results,
        )
        return json.dumps({
            "dimension_type": dimension_type,
            "object": obj_name,
            "records": records,
            "total_count": total,
            "returned": len(records),
        }, default=str)
    except Exception as e:
        return _err(e)


@mcp.tool(name="intacct_get_employees")
async def intacct_get_employees(
    department_id: str = "",
    location_id: str = "",
    status: str = "active",
    max_results: int = 500,
) -> str:
    """Get employees from Sage Intacct Company Config.

    Args:
        department_id: Filter by department ID.
        location_id: Filter by location ID.
        status: Filter by status: "active", "inactive", or "all" (default: "active").
        max_results: Maximum employees to return (default: 500).

    Returns:
        JSON with employee records including EMPLOYEEID, name, DEPARTMENTID, LOCATIONID.
    """
    try:
        parts = []
        if status.lower() != "all":
            parts.append(f"STATUS = '{_status_val(status)}'")
        if department_id:
            parts.append(f"DEPARTMENTID = '{_xesc(department_id)}'")
        if location_id:
            parts.append(f"LOCATIONID = '{_xesc(location_id)}'")
        records, total = await read_by_query(
            "EMPLOYEE",
            query=_q(*parts),
            fields="EMPLOYEEID,PERSONALINFO.LASTNAME,PERSONALINFO.FIRSTNAME,DEPARTMENTID,LOCATIONID,STATUS,TITLE,STARTDATE,CURRENCY",
            max_items=max_results,
        )
        return json.dumps({"employees": records, "total_count": total, "returned": len(records)}, default=str)
    except Exception as e:
        return _err(e)


# ============================================================================
# TOOLS — UNIVERSAL QUERY
# ============================================================================

@mcp.tool(name="intacct_query")
async def intacct_query(
    object_name: str,
    query: str = "",
    fields: str = "*",
    max_results: int = 200,
) -> str:
    """Universal query — query any Intacct XML API object with SQL-like filters.

    Use intacct_get_schema first to discover field names for any object.

    Query syntax examples:
      "STATUS = 'active'"
      "TOTALAMOUNT > 1000"
      "WHENCREATED >= '2026-01-01' AND WHENCREATED <= '2026-03-31'"
      "VENDORID = 'V001' AND STATE = 'Posted'"

    Common XML API object names:
      AP:          VENDOR, APBILL, APBILLITEM, APPAYMENT, APTERM
      AR:          CUSTOMER, ARINVOICE, ARINVOICEITEM, ARPAYMENT, ARTERM
      GL:          GLACCOUNT, GLBATCH, GLENTRY, GLBUDGET, GLREPORTINGPERIOD
      Cash:        CHECKINGACCOUNT, SAVINGSACCOUNT, CREDITCARDACCOUNT, OTHERRECEIPTS
      Purchasing:  PODOCUMENT, PODOCUMENTITEM, POTERM
      Order Entry: SODOCUMENT, SODOCUMENTITEM, SOTERM
      Inventory:   ITEM, ITEMLOCATION, INVDOCUMENT, WAREHOUSE
      Expenses:    EEREPORT, EEREPORTENTRY, EEPAYMENT
      Projects:    PROJECT, PROJECTTASK, PROJECTRESOURCE, TIMESHEETENTRY
      Fixed Assets: ASSET, ASSETTYPE, DEPRECIATION
      Contracts:   CONTRACT, CONTRACTLINE
      Company:     EMPLOYEE, DEPARTMENT, LOCATION, CLASS, TERRITORY
      Tax:         TAXSCHEDULE, TAXSCHEDULEDETAIL, TAXENTRY
      Consolidation: CONSOLIDATIONLEDGER

    Args:
        object_name: XML API object name (e.g. VENDOR, APBILL, GLACCOUNT).
        query: SQL-like filter (e.g. "STATUS = 'active' AND TOTALAMOUNT > 100").
        fields: Comma-separated field list, or "*" for all (default: "*").
        max_results: Maximum records to return (default: 200, max: 2000).

    Returns:
        JSON with query results and record count.
    """
    try:
        max_results = min(max_results, 2000)
        records, total = await read_by_query(
            object_name.upper(),
            query=query,
            fields=fields,
            max_items=max_results,
        )
        return json.dumps({
            "object": object_name.upper(),
            "query": query,
            "records": records,
            "total_count": total,
            "returned": len(records),
        }, default=str)
    except Exception as e:
        return _err(e)


# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    missing = [
        name for name, val in [
            ("SAGE_COMPANY_ID",      SAGE_COMPANY_ID),
            ("SAGE_USER_ID",         SAGE_USER_ID),
            ("SAGE_USER_PASSWORD",   SAGE_USER_PASSWORD),
            ("SAGE_SENDER_ID",       SAGE_SENDER_ID),
            ("SAGE_SENDER_PASSWORD", SAGE_SENDER_PASSWORD),
        ] if not val
    ]
    if missing:
        print(f"Error: Missing Intacct credentials: {', '.join(missing)}")
        print("Copy .env.template to .env and fill in all values.")
        exit(1)
    mcp.run()
