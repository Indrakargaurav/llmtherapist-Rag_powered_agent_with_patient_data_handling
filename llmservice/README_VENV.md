# Virtual environment (llmservice)

Create and use a local venv named `.venv`:

```bash
cd llmservice
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Run the service: `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`
