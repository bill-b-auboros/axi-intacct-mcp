# Axi Intacct MCP For Claude Desktop

This is an internal Axi tool that connects Claude Desktop to Sage Intacct.

It lets Claude read Intacct data and answer finance questions across AP, AR, GL,
Cash Management, Purchasing, Expenses, Projects, Fixed Assets, Dimensions, and
more — covering all major Intacct modules via 20 read-only tools.

This tool and its configuration are for Axi staff only. All operational rights
for this implementation belong to Axi.

## What It Does

The MCP runs locally on the user's machine and sends read-only requests from
Claude Desktop to the Sage Intacct XML API.

In practical terms, this means Claude can help with questions such as:

- AP vendor lookups and spend by vendor
- Outstanding and paid bills, bill details and line items
- AP payment history
- AR customer balances and outstanding invoices
- GL account balances and journal entry details
- Trial balance and budgets for a reporting period
- Bank accounts and cash transactions
- Purchase orders and expense reports
- Projects, fixed assets, and any other Intacct object via the universal query tool
- Dimension lists (departments, locations, classes, projects, items, warehouses)
- Employee headcount by department or location

The tool does not create, edit, approve, or delete anything in Intacct.

## Installation

Use the platform guide that matches your machine:

- macOS: `docs/INSTALL_MACOS.md`
- Windows: `docs/INSTALL_WINDOWS.md`

### Claude Code Quick Setup

If you are setting this up via Claude Code, run these steps from the project folder
in order. Claude Code can execute each command directly.

**Step 1. Check Python version (must be 3.11 or later)**

```bash
python3 --version
```

**Step 2. Create virtual environment**

```bash
python3 -m venv venv
```

**Step 3. Install dependencies**

```bash
venv/bin/python -m pip install --upgrade pip
venv/bin/pip install -r requirements.txt
```

**Step 4. Create .env from template**

```bash
cp .env.template .env
```

Then open `.env` and fill in:
- `SAGE_COMPANY_ID` — Intacct Company ID (Company > Company Info in Intacct)
- `SAGE_USER_ID` — Intacct user ID for the read-only integration user
- `SAGE_USER_PASSWORD` — Password for that Intacct user
- `SAGE_SENDER_ID` — Web Services sender ID
- `SAGE_SENDER_PASSWORD` — Web Services sender password
- `SAGE_XML_URL` — leave as default unless advised otherwise

**Step 5. Test the server starts**

```bash
venv/bin/python intacct_mcp.py
```

If credentials are missing, you will see a clear error message. If credentials
are correct, the server starts without output. Stop with Ctrl+C.

**Step 6. Get the absolute path to this project folder**

```bash
pwd
```

Note this path. You need it for the Claude Desktop config in Step 7.

**Step 7. Configure Claude Desktop**

Edit or create:

```
~/Library/Application Support/Claude/claude_desktop_config.json
```

Add the `intacct` entry inside `mcpServers`. Replace `/FULL/PATH/TO/axi-intacct-mcp`
with the path from Step 6:

```json
{
  "mcpServers": {
    "intacct": {
      "command": "/FULL/PATH/TO/axi-intacct-mcp/venv/bin/python",
      "args": ["/FULL/PATH/TO/axi-intacct-mcp/intacct_mcp.py"],
      "cwd": "/FULL/PATH/TO/axi-intacct-mcp"
    }
  }
}
```

If the file already exists with other MCP servers, add the `intacct` entry
inside the existing `mcpServers` object. Do not replace the file.

**Step 8. Restart Claude Desktop**

Quit fully with Cmd+Q, then reopen.

**Step 9. Confirm it works**

In a new Claude Desktop conversation, ask:

```
What Intacct tools do you have available?
```

You should see 20 Intacct tools listed.

## Asking Claude For The Best Results

Claude does not need long prompts, but it does need clear ones.

The best results come from questions that state:

- the Intacct module (AP, AR, GL)
- the period and year
- the specific vendor, customer, or account if relevant

## Simple Rules

- Use `Intacct AP` or `accounts payable` for vendor and bill questions.
- Use `Intacct AR` or `accounts receivable` for customer and invoice questions.
- Use `Intacct GL` for journal entries, account balances, and trial balance.
- Include the year for month, quarter, half-year, and YTD questions.
- Use exact dates if the period could be read in more than one way.

## Good Prompt Examples

- `In Intacct AP, what is the total bill amount for vendor VEND-001 in Q1 2026?`
- `In Intacct AR, what invoices are outstanding for customer CUST-101 as of 2026-03-31?`
- `In Intacct GL, show the trial balance for income statement accounts for Q1 2026.`
- `List all active Intacct AP vendors.`
- `What departments are set up in Intacct?`
- `Show me journal entries in the General Journal posted in March 2026.`

## Prompts To Avoid

- `How much did we pay vendor X?` — missing the period and year
- `What are the outstanding invoices?` — missing the module and period
- `Show me the balances` — missing the period and account type

## Multi-Currency Results

If amounts exist in more than one currency in the selected period, Claude should
return totals by currency rather than combining unlike currencies into one total.

## Security Note

- `.env` files contain sensitive credentials and must not be committed to source control.
- Credentials should only be shared through an approved Axi internal channel.
- All Intacct access in this MCP is read-only.
