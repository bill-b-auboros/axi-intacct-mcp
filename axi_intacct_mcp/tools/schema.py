import json
import xml.etree.ElementTree as ET

from ..query import _err
from ..server import mcp
from ..xml_api import _xesc, intacct_xml_request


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
        for field in result.iter("Field"):
            fields.append({
                "name": field.findtext("ID") or field.findtext("Name") or "",
                "type": field.findtext("DATATYPE") or field.findtext("Type") or "",
                "label": field.findtext("LABEL") or field.findtext("Label") or "",
                "required": field.findtext("REQUIRED") or field.findtext("Required") or "",
            })
        if not fields:
            raw = ET.tostring(result, encoding="unicode")
            return json.dumps({"raw": raw[:4000]})
        return json.dumps({"object": object_name.upper(), "fields": fields, "count": len(fields)})
    except Exception as e:
        return _err(e)
