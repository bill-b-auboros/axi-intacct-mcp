import json
import xml.etree.ElementTree as ET
from typing import Any, Optional

from .xml_api import (
    _validate_fields,
    _validate_object_name,
    _validate_query_text,
    _xesc,
    intacct_xml_request,
)


def _elem_to_val(elem: ET.Element) -> Any:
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


async def read_by_query(
    obj: str,
    query: str = "",
    fields: str = "*",
    max_items: Optional[int] = 500,
    page_size: int = 100,
    extra_xml: str = "",
) -> tuple[list, int]:
    safe_obj = _validate_object_name(obj)
    safe_fields = _validate_fields(fields)
    safe_query = _validate_query_text(query)
    unlimited = max_items is None
    effective_page = min(page_size, max_items, 1000) if max_items is not None else min(page_size, 1000)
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
    parts = [c.strip() for c in conditions if c and c.strip()]
    return " AND ".join(parts)


def _iso_to_mdy(date_str: str) -> str:
    if date_str and len(date_str) == 10 and date_str[4] == "-":
        y, m, d = date_str.split("-")
        return f"{m}/{d}/{y}"
    return date_str


def _status_val(status: str) -> str:
    return {"active": "T", "inactive": "F"}.get(status.lower(), status)


def _err(e: Exception) -> str:
    return json.dumps({"error": str(e)})
