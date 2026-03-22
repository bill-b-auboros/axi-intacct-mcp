import json

from ..query import _err, _iso_to_mdy, _q, _status_val, read_by_query
from ..server import mcp
from ..xml_api import _xesc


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
            "checking": "CHECKINGACCOUNT",
            "savings": "SAVINGSACCOUNT",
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
        "location": "LOCATION",
        "class": "CLASS",
        "project": "PROJECT",
        "item": "ITEM",
        "warehouse": "WAREHOUSE",
        "territory": "TERRITORY",
        "costtype": "COSTTYPE",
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
