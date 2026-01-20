from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from src.csv_agent_test import default_results_path, read_csv_rows, run_agent, sanitize_filename

router = APIRouter(prefix="/ui", tags=["UI"])

REPO_ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = REPO_ROOT / "data" / "uploads"
RESULTS_DIR = REPO_ROOT / "data" / "results"

try:
    import multipart  # type: ignore # noqa: F401

    _MULTIPART_OK = True
except Exception:
    _MULTIPART_OK = False


def _ensure_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def _safe_upload_path(filename: str) -> Path:
    name = sanitize_filename(filename)
    if not name.lower().endswith(".csv"):
        name = f"{name}.csv"
    return UPLOAD_DIR / name


def _safe_results_path(filename: str) -> Path:
    name = sanitize_filename(filename)
    if not name.lower().endswith(".csv"):
        name = f"{name}.csv"
    return RESULTS_DIR / name


@router.get("", response_class=HTMLResponse)
def ui_home() -> HTMLResponse:
    _ensure_dirs()
    html = """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>CSV Agent Tester</title>
    <style>
      body { font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial; margin: 24px; }
      .row { display: flex; gap: 24px; align-items: flex-start; flex-wrap: wrap; }
      .card { border: 1px solid #e5e7eb; border-radius: 12px; padding: 16px; min-width: 320px; background: #fff; }
      h1 { margin: 0 0 12px 0; font-size: 20px; }
      h2 { margin: 0 0 12px 0; font-size: 16px; }
      label { display: block; font-size: 12px; color: #374151; margin-bottom: 6px; }
      input, select, button { padding: 10px; border-radius: 10px; border: 1px solid #d1d5db; width: 100%; box-sizing: border-box; }
      button { background: #111827; color: white; cursor: pointer; border: 0; }
      button:disabled { background: #9ca3af; cursor: not-allowed; }
      .muted { color: #6b7280; font-size: 12px; }
      table { border-collapse: collapse; width: 100%; }
      th, td { border: 1px solid #e5e7eb; padding: 8px; font-size: 12px; vertical-align: top; }
      th { background: #f9fafb; text-align: left; }
      .error { color: #b91c1c; white-space: pre-wrap; }
      .ok { color: #065f46; }
      .actions { display: flex; gap: 12px; }
      .actions > * { flex: 1; }
      .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #f3f4f6; }
      .pill.ok { background: #dcfce7; color: #166534; }
      .pill.no { background: #fee2e2; color: #991b1b; }
    </style>
  </head>
  <body>
    <h1>CSV Agent Tester</h1>
    <div class="muted">Upload CSV → preview → choose file + row count → run → view results + download</div>
    <div class="row" style="margin-top: 16px;">
      <div class="card" style="flex: 1;">
        <h2>1) Upload CSV</h2>
        <form action="/ui/upload" method="post" enctype="multipart/form-data">
          <label>CSV file (columns: researcher_uuid, publication_uuid)</label>
          <input type="file" name="file" accept=".csv,text/csv" required />
          <div style="height: 10px;"></div>
          <button type="submit">Upload</button>
        </form>
        <div id="uploadHint" class="muted" style="margin-top: 10px;"></div>
      </div>

      <div class="card" style="flex: 2;">
        <h2>2) Select file + run</h2>
        <div class="actions">
          <div>
            <label>Uploaded CSV</label>
            <select id="fileSelect"></select>
          </div>
          <div>
            <label>How many rows to test</label>
            <input id="countInput" type="number" min="1" value="10" />
            <div id="countHint" class="muted"></div>
          </div>
        </div>
        <div style="height: 10px;"></div>
        <div class="actions">
          <button id="previewBtn" type="button">Preview</button>
          <button id="runBtn" type="button">Run agent</button>
        </div>
        <div id="runError" class="error" style="margin-top: 10px;"></div>
        <div id="runOk" class="muted" style="margin-top: 10px;"></div>
      </div>
    </div>

    <div class="row" style="margin-top: 16px;">
      <div class="card" style="flex: 1;">
        <h2>Preview (first rows)</h2>
        <div id="previewArea" class="muted">Select a file and click Preview.</div>
      </div>
      <div class="card" style="flex: 2;">
        <h2>Results</h2>
        <div id="resultsArea" class="muted">Run the agent to see results here.</div>
      </div>
    </div>

    <script>
      async function refreshFiles() {
        const res = await fetch('/ui/api/files');
        const data = await res.json();
        const sel = document.getElementById('fileSelect');
        sel.innerHTML = '';
        for (const f of data.files) {
          const opt = document.createElement('option');
          opt.value = f;
          opt.textContent = f;
          sel.appendChild(opt);
        }
        if (data.files.length === 0) {
          const opt = document.createElement('option');
          opt.value = '';
          opt.textContent = '(no uploads yet)';
          sel.appendChild(opt);
        }
      }

      async function refreshStatus() {
        const res = await fetch('/ui/api/status');
        const st = await res.json();
        const uploadHint = document.getElementById('uploadHint');
        if (!st.multipart_ok) {
          uploadHint.innerHTML = '<span class="error">File upload requires python-multipart. Install deps and restart the server.</span>';
        } else {
          uploadHint.textContent = '';
        }
        if (!st.openrouter_key_set) {
          document.getElementById('runError').textContent =
            'OPENROUTER_API_KEY is not set. Put it in .env and restart the server.';
        }
      }

      function renderTable(rows) {
        if (!rows || rows.length === 0) return '<div class="muted">No rows.</div>';
        const cols = Object.keys(rows[0]);
        let html = '<table><thead><tr>';
        for (const c of cols) html += `<th>${c}</th>`;
        html += '</tr></thead><tbody>';
        for (const r of rows) {
          html += '<tr>';
          for (const c of cols) {
            const v = (r[c] === null || r[c] === undefined) ? '' : String(r[c]);
            html += `<td>${v.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}</td>`;
          }
          html += '</tr>';
        }
        html += '</tbody></table>';
        return html;
      }

      async function previewSelected() {
        const file = document.getElementById('fileSelect').value;
        if (!file) return;
        const res = await fetch(`/ui/api/preview?file=${encodeURIComponent(file)}`);
        const data = await res.json();
        const countInput = document.getElementById('countInput');
        countInput.max = data.row_count;
        document.getElementById('countHint').textContent = `Max: ${data.row_count}`;
        document.getElementById('previewArea').innerHTML = renderTable(data.preview);
      }

      async function runAgent() {
        document.getElementById('runError').textContent = '';
        document.getElementById('runOk').textContent = '';
        const file = document.getElementById('fileSelect').value;
        const count = parseInt(document.getElementById('countInput').value || '0', 10);
        if (!file || !count) return;
        document.getElementById('runBtn').disabled = true;
        try {
          const res = await fetch('/ui/api/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ file_name: file, count: count })
          });
          const data = await res.json();
          if (!res.ok) {
            document.getElementById('runError').textContent = data.detail || 'Run failed';
            return;
          }
          document.getElementById('runOk').innerHTML =
            `Saved results: <a href="/ui/download?file=${encodeURIComponent(data.result_file)}">${data.result_file}</a>`;
          document.getElementById('resultsArea').innerHTML = renderTable(data.results);
        } finally {
          document.getElementById('runBtn').disabled = false;
        }
      }

      document.getElementById('previewBtn').addEventListener('click', previewSelected);
      document.getElementById('runBtn').addEventListener('click', runAgent);
      document.getElementById('fileSelect').addEventListener('change', previewSelected);

      refreshStatus().then(() => refreshFiles().then(previewSelected));
    </script>
  </body>
</html>
    """
    return HTMLResponse(html)

@router.get("/api/status")
def api_status() -> JSONResponse:
    return JSONResponse(
        {
            "multipart_ok": _MULTIPART_OK,
            "openrouter_key_set": bool(os.getenv("OPENROUTER_API_KEY")),
        }
    )


if _MULTIPART_OK:
    from fastapi import File  # noqa: E402

    @router.post("/upload")
    async def upload_csv(file: UploadFile = File(...)) -> RedirectResponse:
        _ensure_dirs()
        if not file.filename:
            raise HTTPException(status_code=400, detail="Missing filename")
        path = _safe_upload_path(file.filename)
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file")
        path.write_bytes(content)
        return RedirectResponse(url="/ui", status_code=303)
else:

    @router.post("/upload")
    async def upload_csv_unavailable(_: Request) -> JSONResponse:
        raise HTTPException(
            status_code=400,
            detail='File upload requires "python-multipart". Install deps and restart the server.',
        )


@router.get("/api/files")
def api_files() -> JSONResponse:
    _ensure_dirs()
    files = sorted([p.name for p in UPLOAD_DIR.glob("*.csv")])
    return JSONResponse({"files": files})


@router.get("/api/preview")
def api_preview(file: str) -> JSONResponse:
    _ensure_dirs()
    target = _safe_upload_path(file)
    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    # Detect CSV shape by header and render an appropriate preview.
    with target.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise HTTPException(status_code=400, detail="CSV has no header")
        fields = [c.strip() for c in reader.fieldnames if c]

    # Input CSV: researcher_uuid/publication_uuid -> show parsed preview
    if "researcher_uuid" in fields and "publication_uuid" in fields:
        try:
            rows = read_csv_rows(target)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        preview = [
            {
                "row_index": r.row_index,
                "researcher_uuid": r.researcher_uuid,
                "publication_uuid": r.publication_uuid,
            }
            for r in rows[:20]
        ]
        return JSONResponse({"kind": "input", "row_count": len(rows), "preview": preview})

    # Result CSV: show as-is
    preview_rows: list[dict[str, Any]] = []
    row_count = 0
    with target.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            row_count += 1
            if len(preview_rows) < 20:
                preview_rows.append(row)
    return JSONResponse({"kind": "generic", "row_count": row_count, "preview": preview_rows})


class RunRequest(BaseModel):
    file_name: str = Field(..., description="Uploaded CSV filename")
    count: int = Field(..., gt=0, description="How many rows to test")


@router.post("/api/run")
def api_run(req: RunRequest) -> JSONResponse:
    _ensure_dirs()

    input_path = _safe_upload_path(req.file_name)
    if not input_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        rows = read_csv_rows(input_path)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail='Selected file is not an input CSV. Please choose a CSV with columns: "researcher_uuid,publication_uuid".',
        )
    row_count = len(rows)
    if req.count > row_count:
        raise HTTPException(status_code=400, detail=f"count must be <= {row_count}")

    # Keep the same default naming (agent_test_results_<csv>_<date>) but always store in RESULTS_DIR
    out_name = default_results_path(input_path).name
    final_out = RESULTS_DIR / out_name

    # Use host.docker.internal to reach host from container, fallback to localhost for local dev
    api_url = os.getenv("MATCHER_API_URL", "http://host.docker.internal:8000")
    _, results = run_agent(input_path, req.count, out_path=final_out, api_base_url=api_url)

    # Render-friendly JSON
    return JSONResponse(
        {
            "result_file": final_out.name,
            "results": [
                {
                    "row_index": r.row_index,
                    "researcher_uuid": r.researcher_uuid,
                    "publication_uuid": r.publication_uuid,
                    "is_match": r.is_match,
                    "confidence": r.confidence,
                    "duration_ms": r.duration_ms,
                    "reasoning": r.reasoning,
                    "error": r.error,
                }
                for r in results
            ],
        }
    )


@router.get("/download")
def download(file: str) -> FileResponse:
    _ensure_dirs()
    path = _safe_results_path(file)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Result file not found")
    return FileResponse(path, media_type="text/csv", filename=path.name)

