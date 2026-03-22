# Axi Intacct MCP Install Guide For Windows

## What This Does

This sets up the Axi Intacct MCP server so Claude Desktop can query Sage Intacct data.

## Prerequisites

- Claude Desktop installed and signed in
- Python 3.11 or later (`python --version` to check)
- Intacct XML API credentials (Company ID, User ID, User Password, Sender ID, Sender Password) from your Axi contact

## Step 1. Create the Python environment

Open PowerShell in this project folder and run:

```powershell
py -3 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If `py` is not found, use `python` instead of `py -3`.

## Step 2. Create your .env file

```powershell
Copy-Item .env.template .env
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

```powershell
.\venv\Scripts\python.exe .\intacct_mcp.py
```

If it starts without errors, stop it with Ctrl+C.

## Step 4. Configure Claude Desktop

Edit or create this file:

```
%APPDATA%\Claude\claude_desktop_config.json
```

Add an `intacct` entry inside `mcpServers`. Use the absolute path to this project folder.
For example, if this folder is at `C:\Axi\axi-intacct-mcp`:

```json
{
  "mcpServers": {
    "intacct": {
      "command": "C:\\Axi\\axi-intacct-mcp\\venv\\Scripts\\python.exe",
      "args": [
        "C:\\Axi\\axi-intacct-mcp\\intacct_mcp.py"
      ],
      "cwd": "C:\\Axi\\axi-intacct-mcp"
    }
  }
}
```

If the file already has other MCP servers, add the `intacct` entry inside the existing
`mcpServers` object. Do not replace the whole file.

## Step 5. Restart Claude Desktop

Quit Claude Desktop fully and reopen it.

## Step 6. Confirm it works

In a new Claude Desktop conversation, ask:

```
What Intacct tools do you have available?
```

You should see 20 Intacct tools listed.

## Notes

- Do not share the `.env` file outside of Axi.
- If Claude stops seeing the tools after an update, fully quit Claude Desktop and reopen it.
- All access is read-only. Nothing in Intacct is changed by this tool.
