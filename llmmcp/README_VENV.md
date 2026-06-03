# Virtual environment (llmmcp)

Create and use a local venv named `.venv`:

```bash
cd llmmcp
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Run MCP server (optional): `python patientmcp.py` or `python knowledgemcp.py`
