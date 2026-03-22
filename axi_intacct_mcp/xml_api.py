import asyncio
import re
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Optional

import httpx

from .config import (
    SAGE_COMPANY_ID,
    SAGE_SENDER_ID,
    SAGE_SENDER_PASSWORD,
    SAGE_USER_ID,
    SAGE_USER_PASSWORD,
    SAGE_XML_URL,
)

_SAFE_OBJECT_RE = re.compile(r"^[A-Z0-9_]+$")
_SAFE_FIELD_RE = re.compile(r"^[A-Z0-9_.*, ]+$", re.IGNORECASE)

_session_cache: dict = {"session_id": None, "expires_at": None}
_http_client: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=60.0,
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=3),
        )
    return _http_client


def _xesc(s: str) -> str:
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


class _SessionExpiredError(Exception):
    pass


def _check_result(root: ET.Element) -> ET.Element:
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


async def get_session_id() -> str:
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


async def intacct_xml_request(function_xml: str, _retry: bool = True) -> ET.Element:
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
