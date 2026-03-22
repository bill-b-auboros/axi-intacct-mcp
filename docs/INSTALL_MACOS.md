# Axi Intacct MCP Install Guide For macOS

## What This Does

This sets up the Axi Intacct MCP server so Claude Desktop can query Sage Intacct data.

## Prerequisites

- Claude Desktop installed and signed in
- Python 3.11 or later (`python3 --version` to check)
- Intacct XML API credentials (Company ID, User ID, User Password, Sender ID, Sender Password) from your Axi contact

## Step 1. Create the Python environment

From this project folder, run:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Step 2. Create your .env file

```bash
cp .env.template .env
```

Open `.env` in a text editor and fill in all values:

```
SAGE_COMPANY_ID=your_company_id_here
SAGE_USER_ID=your_user_id_here
SAGE_USER_PASSWORD=your_user_password_here
SAGE_SENDER_ID=your_sender_id_here
SAGE_SENDER_PASSWORD=your_sender_password_here
SAGE_XML_URL=https://api.intacct.com/ia/xml/xmlgw.phtml
```

## Step 3. Test the server starts

```bash
venv/bin/python intacct_mcp.py
```

If it starts without errors, stop it with Ctrl+C.

## Step 4. Configure Claude Desktop

Edit or create this file:

```
~/Library/Application Support/Claude/claude_desktop_config.json
```

Add an `intacct` entry inside `mcpServers`. Use the absolute path to this project folder.
For example, if this folder is at `/Users/jamie/Axi/axi-intacct-mcp`:

```json
{
  "mcpServers": {
    "intacct": {
      "command": "/Users/jamie/Axi/axi-intacct-mcp/venv/bin/python",
      "args": [
        "/Users/jamie/Axi/axi-intacct-mcp/intacct_mcp.py"
      ],
      "cwd": "/Users/jamie/Axi/axi-intacct-mcp"
    }
  }
}
```

If the file already has other MCP servers, add the `intacct` entry inside the existing
`mcpServers` object. Do not replace the whole file.

## Step 5. Restart Claude Desktop

Quit Claude Desktop fully with Cmd+Q, then reopen it.

## Step 6. Confirm it works

In a new Claude Desktop conversation, ask:

```
What Intacct tools do you have available?
```

You should see 20 Intacct tools listed.

## Notes

- Do not share the `.env` file outside of Axi.
- If Claude stops seeing the tools after an update, quit Claude Desktop with Cmd+Q and reopen it.
- All access is read-only. Nothing in Intacct is changed by this tool.
