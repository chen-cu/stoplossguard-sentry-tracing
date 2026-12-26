"""Zero-dependency interactive web demo for StopLossGuard (v1 vs v2 Sentry Agent Tracing).

Run:
    python demo_server.py
Open:
    http://127.0.0.1:8765
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from stoplossguard.agent import StopLossGuardAgent
from stoplossguard.telemetry import init_sentry

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

REPORT_PATH = ROOT / "results" / "benchmark_report.json"

HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>StopLossGuard — Sentry Agent Tracing Benchmark & Live Demo</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #121314;
      --surface: #1A1B1D;
      --surface-2: #222428;
      --border: #2C2F35;
      --text: #ECEEF2;
      --muted: #9AA0AA;
      --gold: #C9A962;
      --red: #D9534F;
      --green: #3FA37A;
      --purple: #9B7BFF;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }
    .wrap { max-width: 1220px; margin: 0 auto; padding: 28px 20px 64px; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
      gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 20px; margin-bottom: 24px;
    }
    h1 { margin: 0; font-size: 26px; font-weight: 700; letter-spacing: -0.02em; }
    .subtitle { color: var(--muted); font-size: 14px; margin-top: 6px; }
    .tag {
      display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 11px;
      padding: 3px 8px; border-radius: 4px; background: var(--surface-2); border: 1px solid var(--border);
      color: var(--gold); margin-right: 6px;
    }
    .kpi-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px; margin-bottom: 24px;
    }
    .kpi {
      background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px;
    }
    .kpi-label { font-size: 12px; color: var(--muted); }
    .kpi-val {
      font-family: 'JetBrains Mono', monospace; font-size: 22px; font-weight: 600;
      margin: 6px 0 4px;
    }
    .kpi-sub { font-family: 'JetBrains Mono', monospace; font-size: 12px; color: var(--muted); }
    .good { color: var(--green); }
    .bad { color: var(--red); }
    .accent { color: var(--gold); }
    .tabs { display: flex; gap: 8px; margin-bottom: 18px; flex-wrap: wrap; }
    .tab-btn {
      background: var(--surface); color: var(--muted); border: 1px solid var(--border);
      padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 500;
    }
    .tab-btn.active { background: var(--surface-2); color: var(--text); border-color: var(--gold); }
    .compare { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    @media (max-width: 900px) { .compare { grid-template-columns: 1fr; } }
    .panel {
      background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 18px;
    }
    .panel-head {
      display: flex; justify-content: space-between; align-items: center;
      margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border);
    }
    .badge {
      font-family: 'JetBrains Mono', monospace; font-size: 11px; padding: 3px 8px; border-radius: 4px;
      font-weight: 600;
    }
    .badge-v1 { background: rgba(217, 83, 79, 0.16); color: var(--red); border: 1px solid rgba(217, 83, 79, 0.35); }
    .badge-v2 { background: rgba(63, 163, 122, 0.16); color: var(--green); border: 1px solid rgba(63, 163, 122, 0.35); }
    .turn-card {
      background: var(--bg); border: 1px solid var(--border); border-radius: 8px;
      padding: 12px 14px; margin-bottom: 12px;
    }
    .turn-q { font-size: 13px; font-weight: 600; color: var(--gold); margin-bottom: 8px; }
    .turn-meta {
      display: flex; flex-wrap: wrap; gap: 8px; font-family: 'JetBrains Mono', monospace;
      font-size: 11px; color: var(--muted); margin-bottom: 8px;
    }
    .chip { background: var(--surface-2); padding: 2px 6px; border-radius: 4px; border: 1px solid var(--border); }
    .tool-list { margin: 8px 0; padding: 0; list-style: none; font-family: 'JetBrains Mono', monospace; font-size: 11px; }
    .tool-list li {
      padding: 4px 8px; margin-bottom: 4px; border-radius: 4px;
      background: var(--surface); border-left: 3px solid var(--purple);
      overflow-x: auto;
    }
    .tool-list li.err { border-left-color: var(--red); }
    .tool-list li.big { border-left-color: var(--gold); }
    .answer {
      font-size: 12.5px; white-space: pre-wrap; color: #D5D9E0;
      background: #151618; padding: 10px; border-radius: 6px; border: 1px solid #24262B;
      max-height: 220px; overflow-y: auto;
    }
    .playground {
      margin-top: 28px; background: var(--surface); border: 1px solid var(--border);
      border-radius: 10px; padding: 18px;
    }
    .pg-row { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
    input[type="text"], select {
      background: var(--bg); color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 10px 12px; font-size: 13px;
    }
    input[type="text"] { flex: 1; min-width: 260px; }
    button.run-btn {
      background: var(--gold); color: #121314; border: none; border-radius: 8px;
      padding: 10px 16px; font-weight: 600; cursor: pointer; font-size: 13px;
    }
    button.run-btn:disabled { opacity: 0.55; cursor: wait; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <div><span class="tag">SENTRY AGENT TRACING</span><span class="tag">GEMINI 3.5 FLASH LITE</span><span class="tag">CONVERSATIONS</span></div>
        <h1>StopLossGuard — Pre-Trade Risk Agent Trace Benchmark</h1>
        <div class="subtitle">Side-by-side telemetry comparing v1.0.0 (silent failures + unbounded audit log) vs v2.0.0 (typed normalization + error propagation + payload compaction).</div>
      </div>
    </header>

    <section class="kpi-grid" id="kpi-grid"></section>

    <div class="tabs" id="scenario-tabs"></div>
    <section class="compare" id="compare-view"></section>

    <section class="playground">
      <div style="font-weight:600;font-size:15px;">Live Agent Runner (sends real traces to Sentry)</div>
      <div class="subtitle">Test any pre-trade risk prompt against v1.0.0 or v2.0.0 and inspect the returned Sentry Trace ID immediately.</div>
      <div class="pg-row">
        <select id="pg-mode">
          <option value="v2">v2.0.0 (Fixed)</option>
          <option value="v1">v1.0.0 (Buggy Baseline)</option>
        </select>
        <input id="pg-prompt" type="text" value="Check whether 2449.TW has any active TWSE disposition on 2026-12-26 and simulate buying 100 shares at 148 TWD." />
        <button class="run-btn" id="pg-run">Run &amp; Trace</button>
      </div>
      <div id="pg-output" style="margin-top:14px;"></div>
    </section>
  </div>

<script>
let REPORT = null;
let ACTIVE_SCENARIO = 0;

function fmt(n) { return Number(n).toLocaleString(); }

function renderKpis() {
  const v1 = REPORT.v1.totals;
  const v2 = REPORT.v2.totals;
  const tokSaved = ((1 - v2.total_tokens / Math.max(1, v1.total_tokens)) * 100).toFixed(1);
  const latSaved = ((1 - v2.latency_ms / Math.max(1, v1.latency_ms)) * 100).toFixed(1);
  const cards = [
    {
      label: 'Total Tokens (3 Conversations / 7 Turns)',
      val: `${fmt(v1.total_tokens)} → ${fmt(v2.total_tokens)}`,
      sub: `${tokSaved}% fewer tokens burned`,
      cls: 'good'
    },
    {
      label: 'End-to-End Latency',
      val: `${(v1.latency_ms/1000).toFixed(1)}s → ${(v2.latency_ms/1000).toFixed(1)}s`,
      sub: `${latSaved}% faster across suite`,
      cls: 'good'
    },
    {
      label: 'Compliance & Calendar Checks',
      val: `${v1.checks_passed}/${v1.checks_total} → ${v2.checks_passed}/${v2.checks_total}`,
      sub: `v1 missed 2449.TW calendar window (2026-12-30)`,
      cls: v2.checks_passed === v2.checks_total ? 'good' : 'bad'
    },
    {
      label: 'Silent Degraded Tool Calls',
      val: `${v1.silent_degraded_tools} → ${v2.silent_degraded_tools}`,
      sub: `v2 surfaces real SpanStatus.ERROR (${v2.tool_errors} caught)`,
      cls: 'accent'
    },
  ];
  document.getElementById('kpi-grid').innerHTML = cards.map(c => `
    <div class="kpi">
      <div class="kpi-label">${c.label}</div>
      <div class="kpi-val ${c.cls}">${c.val}</div>
      <div class="kpi-sub">${c.sub}</div>
    </div>
  `).join('');
}

function renderPanel(mode, sc) {
  const badgeCls = mode === 'v1' ? 'badge-v1' : 'badge-v2';
  const ev = sc.evaluation;
  const checksHtml = ev.checks.map(c =>
    `<span class="chip" style="color:${c.passed ? 'var(--green)' : 'var(--red)'}">${c.passed ? 'PASS' : 'FAIL'} ${c.name}</span>`
  ).join(' ');
  const turnsHtml = sc.turns.map(t => {
    const toolsHtml = (t.tool_calls || []).map(tc => {
      const cls = !tc.ok ? 'err' : (tc.payload_chars > 5000 ? 'big' : '');
      return `<li class="${cls}"><b>${tc.tool}</b>(${JSON.stringify(tc.args)}) — ${fmt(tc.payload_chars)} chars ${tc.ok ? 'OK' : 'ERROR'}</li>`;
    }).join('');
    return `
      <div class="turn-card">
        <div class="turn-q">Turn ${t.turn}: ${t.user_message}</div>
        <div class="turn-meta">
          <span class="chip">trace: ${t.trace_id.slice(0, 12)}</span>
          <span class="chip">in: ${fmt(t.input_tokens)}</span>
          <span class="chip">out: ${fmt(t.output_tokens)}</span>
          <span class="chip">llm: ${t.llm_calls}</span>
          <span class="chip">${t.latency_ms}ms</span>
        </div>
        ${toolsHtml ? `<ul class="tool-list">${toolsHtml}</ul>` : ''}
        <div class="answer">${t.answer.replace(/</g, '&lt;')}</div>
      </div>
    `;
  }).join('');

  return `
    <div class="panel">
      <div class="panel-head">
        <div>
          <span class="badge ${badgeCls}">${mode.toUpperCase()}</span>
          <span style="margin-left:8px;font-family:'JetBrains Mono',monospace;font-size:12px;color:var(--muted)">${sc.conversation_id}</span>
        </div>
        <div style="font-family:'JetBrains Mono',monospace;font-size:12px;">${ev.passed}/${ev.total} checks</div>
      </div>
      <div style="margin-bottom:12px;display:flex;flex-wrap:wrap;gap:6px;">${checksHtml}</div>
      ${turnsHtml}
    </div>
  `;
}

function renderScenario(idx) {
  ACTIVE_SCENARIO = idx;
  const scenarios = REPORT.v1.scenarios;
  document.getElementById('scenario-tabs').innerHTML = scenarios.map((sc, i) => `
    <button class="tab-btn ${i === idx ? 'active' : ''}" onclick="renderScenario(${i})">${i+1}. ${sc.title}</button>
  `).join('');
  document.getElementById('compare-view').innerHTML =
    renderPanel('v1', REPORT.v1.scenarios[idx]) + renderPanel('v2', REPORT.v2.scenarios[idx]);
}

async function boot() {
  const r = await fetch('/api/report');
  REPORT = await r.json();
  renderKpis();
  renderScenario(0);
}

document.getElementById('pg-run').addEventListener('click', async () => {
  const btn = document.getElementById('pg-run');
  const mode = document.getElementById('pg-mode').value;
  const prompt = document.getElementById('pg-prompt').value.trim();
  if (!prompt) return;
  btn.disabled = true;
  btn.textContent = 'Running...';
  try {
    const r = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode, prompt })
    });
    const data = await r.json();
    document.getElementById('pg-output').innerHTML = `
      <div class="turn-card">
        <div class="turn-meta">
          <span class="chip">mode: ${mode}</span>
          <span class="chip">trace_id: ${data.trace_id}</span>
          <span class="chip">conv: ${data.conversation_id}</span>
          <span class="chip">in: ${fmt(data.input_tokens)}</span>
          <span class="chip">out: ${fmt(data.output_tokens)}</span>
          <span class="chip">${data.latency_ms}ms</span>
        </div>
        <div class="answer">${(data.answer || data.error || '').replace(/</g, '&lt;')}</div>
      </div>
    `;
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run & Trace';
  }
});

boot();
</script>
</body>
</html>
"""


class DemoHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/report":
            if not REPORT_PATH.exists():
                self._send_json({"error": "Run run_experiment.py first."}, status=404)
                return
            self._send_json(json.loads(REPORT_PATH.read_text(encoding="utf-8")))
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/api/ask":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            mode = body.get("mode", "v2")
            prompt = body.get("prompt", "")
            agent = StopLossGuardAgent(mode=mode, scenario_id="live_demo")
            result = agent.ask(prompt)
            import sentry_sdk

            sentry_sdk.flush(timeout=5.0)
            self._send_json(result)
        except Exception as exc:
            self._send_json(
                {
                    "error": f"{type(exc).__name__}: {exc}",
                    "trace_id": "",
                    "conversation_id": "",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_ms": 0,
                },
                status=500,
            )

    def log_message(self, format: str, *args: Any) -> None:
        pass


def main() -> None:
    init_sentry(version="2.0.0", environment="live-demo")
    port = int(os.environ.get("PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), DemoHandler)
    print(f"StopLossGuard Demo running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
