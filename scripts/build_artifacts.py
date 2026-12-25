#!/usr/bin/env python3
"""Generate publication-grade walkthrough charts (PNG) and the interactive AuditGate
HTML Review Desk (docs/index.html) strictly from real measured benchmark_results.json
and live_harness traces. Zero fabricated or hardcoded numbers."""

from __future__ import annotations

import json
import html
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
ASSETS = ROOT / "assets"
DOCS = ROOT / "docs"

# Configure Chinese-capable sans-serif font cleanly on Linux
plt.rcParams["font.sans-serif"] = [
    "Noto Sans CJK SC", "WenQuanYi Micro Hei", "SimHei", "DejaVu Sans"
]
plt.rcParams["axes.unicode_minus"] = False


def load_data():
    bench = json.loads((OUT / "benchmark_results.json").read_text(encoding="utf-8"))
    pre_fix_path = OUT / "benchmark_results_pre_id_fix.json"
    pre_fix = json.loads(pre_fix_path.read_text(encoding="utf-8")) if pre_fix_path.is_file() else None
    live_path = OUT / "live_harness" / "AG-SHOWCASE_hardened" / "live_summary.json"
    live = json.loads(live_path.read_text(encoding="utf-8")) if live_path.is_file() else None
    gold = json.loads((ROOT / "eval_gold" / "ground_truth.json").read_text(encoding="utf-8"))
    return bench, pre_fix, live, gold


def fig1_comparison(bench: dict) -> None:
    """Side-by-side Baseline v0.1.0 vs AuditGate metrics across Organic & Controlled Stress."""
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    tracks = [
        ("organic", "Track 1: Organic Local Spark-X2.6-1.7B\n(12 Cases, Zero Fault Injection)"),
        ("controlled_stress", "Track 2: Controlled Blind-Spot Stress\n(9 Mechanical Traps + 3 Semantic Cases)"),
    ]
    c_base = "#D9534F"
    c_hard = "#1F6FEB"

    for ax, (tkey, title) in zip(axes, tracks):
        sb = bench["summary"][tkey]["baseline"]
        sh = bench["summary"][tkey]["hardened"]

        # Metrics:
        # 1. Silent Escape Rate on broken mechanical cases (%)
        # 2. Gate Catch Rate on broken mechanical cases (%)
        # 3. Mechanical Strict Pass Rate (9 cases, %)
        # 4. Overall 12-Case Strict Pass Rate (%)
        b_esc = sb["silentEscapeRate"] * 100
        h_esc = sh["silentEscapeRate"] * 100
        b_catch = (sb["gateCaughtCount"] / max(1, sb["initialBrokenMechanical"])) * 100
        h_catch = (sh["gateCaughtCount"] / max(1, sh["initialBrokenMechanical"])) * 100
        b_mp = sb["finalStrictPassRateMechanical"] * 100
        h_mp = sh["finalStrictPassRateMechanical"] * 100
        b_all = (sb["finalStrictPassAll12"] / sb["totalCases"]) * 100
        h_all = (sh["finalStrictPassAll12"] / sh["totalCases"]) * 100

        labels = [
            "Silent Escape\n(lower is better)",
            "Defect Catch\nRate",
            "Mechanical Strict\nPass (9 cases)",
            "Overall Strict\nPass (12 cases)",
        ]
        b_vals = [b_esc, b_catch, b_mp, b_all]
        h_vals = [h_esc, h_catch, h_mp, h_all]

        x = np.arange(len(labels))
        w = 0.35
        bars1 = ax.bar(x - w / 2, b_vals, w, label="Baseline SparkACEHarness v0.1.0", color=c_base, alpha=0.88, edgecolor="#222", linewidth=0.6)
        bars2 = ax.bar(x + w / 2, h_vals, w, label="AuditGate Hardened", color=c_hard, alpha=0.92, edgecolor="#222", linewidth=0.6)

        ax.set_title(title, fontsize=11, fontweight="bold", pad=12, color="#111827")
        ax.set_ylim(0, 118)
        ax.set_ylabel("Percentage (%)", fontsize=10, color="#374151")
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.8, color="#1F2937")
        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#9CA3AF")
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        for bars in (bars1, bars2):
            for b in bars:
                v = b.get_height()
                ax.annotate(
                    f"{v:.1f}%",
                    xy=(b.get_x() + b.get_width() / 2, v),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=8.2,
                    fontweight="bold",
                    color="#111827",
                )

    handles, leg_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, leg_labels, loc="upper center", ncol=2, frameon=False, fontsize=10, bbox_to_anchor=(0.5, 0.99))
    fig.suptitle(
        "Spark-X2.6-1.7B (Q4_K_M, CPU Offline) — Baseline v0.1.0 vs. AuditGate Delivery Gate",
        fontsize=12.5, fontweight="bold", y=1.04, color="#0F172A"
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    ASSETS.mkdir(parents=True, exist_ok=True)
    fig.savefig(ASSETS / "fig1_gate_comparison.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig2_case_matrix(bench: dict) -> None:
    """12-case x 4-column outcome matrix (Organic Base/Hard + Stress Base/Hard)."""
    case_ids = [
        "AG-A1", "AG-A2", "AG-A3",
        "AG-B1", "AG-B2", "AG-B3",
        "AG-C1", "AG-C2", "AG-C3",
        "AG-D1", "AG-D2", "AG-D3",
    ]
    cols = [
        ("organic", "baseline", "Organic\nBaseline v0.1.0"),
        ("organic", "hardened", "Organic\nAuditGate"),
        ("controlled_stress", "baseline", "Stress Trap\nBaseline v0.1.0"),
        ("controlled_stress", "hardened", "Stress Trap\nAuditGate"),
    ]
    lookup = {}
    for tk in ("organic", "controlled_stress"):
        for r in bench["tracks"][tk]:
            lookup[(tk, r["mode"], r["caseId"])] = r

    # Status codes:
    # 0 = Silent Escape (RED)
    # 1 = Caught & Recovered to Strict Pass (BLUE)
    # 2 = Clean Pass Attempt 1 (GREEN)
    # 3 = Failed / Unresolved (AMBER)
    palette = {
        0: ("#FEE2E2", "#991B1B", "SILENT ESCAPE"),
        1: ("#DBEAFE", "#1E40AF", "CAUGHT -> FIXED"),
        2: ("#DCFCE7", "#166534", "PASS (1st try)"),
        3: ("#FEF3C7", "#92400E", "UNRESOLVED"),
    }

    fig, ax = plt.subplots(figsize=(11.5, 6.4), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_xlim(0, len(cols))
    ax.set_ylim(0, len(case_ids))
    ax.invert_yaxis()

    for r_idx, cid in enumerate(case_ids):
        for c_idx, (tk, mode, _) in enumerate(cols):
            rec = lookup[(tk, mode, cid)]
            if rec["finalStrictPass"] and rec["gateTriggeredCount"] > 0:
                code = 1
                txt = f"CAUGHT ({rec['gateTriggeredCount']}x)\n-> PASS"
            elif rec["finalStrictPass"]:
                code = 2
                txt = "PASS\n(Attempt 1)"
                if rec["group"] == "D":
                    txt = f"PASS (Math/Date)\nRev={int(rec['humanReviewRecall']*100)}%"
            elif rec["silentEscape"]:
                code = 0
                txt = "SILENT ESCAPE\n(0 gate hits)"
            else:
                code = 3
                txt = f"UNRESOLVED\n({rec['gateTriggeredCount']}x hits)"
            bg, fg, _ = palette[code]
            rect = mpatches.FancyBboxPatch(
                (c_idx + 0.05, r_idx + 0.08), 0.90, 0.84,
                boxstyle="round,pad=0.02,rounding_size=0.08",
                facecolor=bg, edgecolor=fg, linewidth=1.0
            )
            ax.add_patch(rect)
            ax.text(
                c_idx + 0.5, r_idx + 0.5, txt,
                ha="center", va="center", fontsize=8.3, fontweight="bold", color=fg
            )

    # Group separator lines
    for y_sep in (3, 6, 9):
        ax.axhline(y_sep, color="#334155", linewidth=1.6, linestyle="-")

    row_labels = [
        "AG-A1 (Banner+Sub)", "AG-A2 (Banner+3Cat)", "AG-A3 (Total+2Row)",
        "AG-B1 (Trunc SUM)", "AG-B2 (Double SUM)", "AG-B3 (Col+#REF!)",
        "AG-C1 (Chimera 25)", "AG-C2 (Chimera 24)", "AG-C3 (Chimera 25)",
        "AG-D1 (GPU->Test)", "AG-D2 (Alcohol->Mtg)", "AG-D3 (Split+NoInv)",
    ]
    ax.set_yticks(np.arange(len(case_ids)) + 0.5)
    ax.set_yticklabels(row_labels, fontsize=9, fontweight="bold", color="#0F172A")
    ax.set_xticks(np.arange(len(cols)) + 0.5)
    ax.set_xticklabels([c[2] for c in cols], fontsize=9.5, fontweight="bold", color="#0F172A")
    ax.xaxis.tick_top()
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0)

    ax.set_title(
        "AuditGate 12-Case Outcome Matrix — Real Offline Spark-X2.6-1.7B-Q4_K_M (temp=0, seed=42)",
        fontsize=11.8, fontweight="bold", pad=28, color="#0F172A"
    )
    plt.tight_layout()
    fig.savefig(ASSETS / "fig2_case_matrix.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig3_ablation_and_latency(bench: dict, pre_fix: dict | None) -> None:
    """Shows the real iterative discovery (v0.1.0 -> AuditGate v1 -> AuditGate v2 w/ ID-year fix)
    plus latency overhead breakdown."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.0, 4.5), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    # Left: 3-stage progression on Track 2 (9 mechanical blind spots)
    sb = bench["summary"]["controlled_stress"]["baseline"]
    sh = bench["summary"]["controlled_stress"]["hardened"]
    stages = ["Baseline\nv0.1.0\n(241b2d51)"]
    caught = [sb["gateCaughtCount"]]
    passed = [sb["finalStrictPassMechanical"]]
    if pre_fix:
        sp = pre_fix["summary"]["controlled_stress"]["hardened"]
        stages.append("AuditGate v1\n(Before ID-Year\nRegex Fix)")
        caught.append(sp["gateCaughtCount"])
        passed.append(sp["finalStrictPassMechanical"])
    stages.append("AuditGate v2\n(Final Patch\n+ ID-Year Fix)")
    caught.append(sh["gateCaughtCount"])
    passed.append(sh["finalStrictPassMechanical"])

    x = np.arange(len(stages))
    w = 0.34
    b1 = ax1.bar(x - w / 2, caught, w, label="Defects Caught (of 9)", color="#2563EB", edgecolor="#1E293B", linewidth=0.6)
    b2 = ax1.bar(x + w / 2, passed, w, label="Recovered Strict Pass (of 9)", color="#10B981", edgecolor="#1E293B", linewidth=0.6)
    ax1.set_ylim(0, 10.8)
    ax1.set_yticks(range(0, 10, 1))
    ax1.set_xticks(x)
    ax1.set_xticklabels(stages, fontsize=9)
    ax1.set_ylabel("Cases (out of 9 mechanical traps)", fontsize=9.5)
    ax1.set_title("Iterative Hardening Progression\n(Track 2 Controlled Stress, N=9)", fontsize=10.8, fontweight="bold")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(frameon=False, fontsize=8.8, loc="upper left")
    for bars in (b1, b2):
        for bar in bars:
            v = int(bar.get_height())
            ax1.annotate(f"{v}/9", xy=(bar.get_x() + bar.get_width() / 2, v), xytext=(0, 3),
                         textcoords="offset points", ha="center", va="bottom", fontsize=9, fontweight="bold")

    # Right: Latency distribution (clean pass vs recovery turn) on CPU -ngl 0
    org_b = [r["totalLatencyMs"] / 1000 for r in bench["tracks"]["organic"] if r["mode"] == "baseline"]
    org_h_clean = [r["totalLatencyMs"] / 1000 for r in bench["tracks"]["organic"] if r["mode"] == "hardened" and r["gateTriggeredCount"] == 0]
    org_h_rec = [r["totalLatencyMs"] / 1000 for r in bench["tracks"]["organic"] if r["mode"] == "hardened" and r["gateTriggeredCount"] > 0]
    str_h_rec = [r["totalLatencyMs"] / 1000 for r in bench["tracks"]["controlled_stress"] if r["mode"] == "hardened" and r["gateTriggeredCount"] > 0]

    cats = ["Organic\nBaseline\n(all 12)", "Organic\nAuditGate\n(no retry)", "Organic\nAuditGate\n(w/ recovery)", "Stress\nAuditGate\n(w/ recovery)"]
    vals = [
        float(np.median(org_b)) if org_b else 0,
        float(np.median(org_h_clean)) if org_h_clean else 0,
        float(np.median(org_h_rec)) if org_h_rec else 0,
        float(np.median(str_h_rec)) if str_h_rec else 0,
    ]
    colors = ["#94A3B8", "#10B981", "#2563EB", "#4F46E5"]
    bars = ax2.bar(np.arange(len(cats)), vals, width=0.52, color=colors, edgecolor="#1E293B", linewidth=0.6)
    ax2.set_xticks(np.arange(len(cats)))
    ax2.set_xticklabels(cats, fontsize=8.8)
    ax2.set_ylabel("Median End-to-End CPU Latency (s)", fontsize=9.5)
    ax2.set_title("Zero Overhead on Clean Runs;\nBounded +1 Turn Cost Only When Caught", fontsize=10.8, fontweight="bold")
    ax2.set_ylim(0, max(vals + [1]) * 1.25)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    for bar, v in zip(bars, vals):
        ax2.annotate(f"{v:.2f}s", xy=(bar.get_x() + bar.get_width() / 2, v), xytext=(0, 3),
                     textcoords="offset points", ha="center", va="bottom", fontsize=9, fontweight="bold")

    plt.tight_layout()
    fig.savefig(ASSETS / "fig3_ablation_latency.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def build_html_desk(bench: dict, pre_fix: dict | None, live: dict | None, gold: dict) -> None:
    """Build a self-contained static interactive Audit Desk (docs/index.html) for GitHub Pages."""
    DOCS.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": bench["meta"],
        "summary": bench["summary"],
        "pre_fix_summary": pre_fix["summary"] if pre_fix else None,
        "tracks": bench["tracks"],
        "gold": gold,
        "live": live["summary"] if live else None,
    }
    embedded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>AuditGate · Spark × SparkACEHarness 研发决算交付闸门复核台</title>
  <style>
    :root {{
      --bg: #0b1220; --card: #111a2e; --border: #23314f; --text: #e5ecf6;
      --muted: #93a4c3; --accent: #3b82f6; --green: #22c55e; --red: #ef4444; --amber: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; padding: 28px 20px 64px; }}
    h1 {{ font-size: 1.65rem; margin: 0 0 8px; }}
    .subtitle {{ color: var(--muted); margin: 0 0 22px; font-size: 0.96rem; }}
    .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; margin-right: 6px; border: 1px solid var(--border); background: #16223b; color: #cbd5e1; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin: 18px 0 24px; }}
    .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }}
    .kpi .label {{ color: var(--muted); font-size: 0.82rem; }}
    .kpi .val {{ font-size: 1.55rem; font-weight: 700; margin: 4px 0; }}
    .kpi .sub {{ font-size: 0.8rem; color: var(--muted); }}
    .tabs {{ display: flex; gap: 10px; margin-bottom: 16px; flex-wrap: wrap; }}
    .tab {{ background: var(--card); color: var(--text); border: 1px solid var(--border); padding: 8px 16px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 0.9rem; }}
    .tab.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
    .grid {{ display: grid; grid-template-columns: 1.08fr 1.22fr; gap: 18px; align-items: start; }}
    @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
    .panel {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; }}
    th, td {{ text-align: left; padding: 8px 8px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.8rem; }}
    tr.row-item {{ cursor: pointer; }}
    tr.row-item:hover, tr.row-item.selected {{ background: #182744; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 0.75rem; font-weight: 700; }}
    .b-red {{ background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.45); }}
    .b-blue {{ background: rgba(59,130,246,0.18); color: #93c5fd; border: 1px solid rgba(59,130,246,0.45); }}
    .b-green {{ background: rgba(34,197,94,0.18); color: #86efac; border: 1px solid rgba(34,197,94,0.45); }}
    .b-amber {{ background: rgba(245,158,11,0.18); color: #fcd34d; border: 1px solid rgba(245,158,11,0.45); }}
    pre {{ background: #070d18; border: 1px solid var(--border); border-radius: 8px; padding: 11px; overflow-x: auto; font-size: 0.78rem; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; }}
    .sec-title {{ font-size: 0.92rem; font-weight: 700; margin: 14px 0 6px; color: #bfdbfe; }}
    .compare-box {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    @media (max-width: 650px) {{ .compare-box {{ grid-template-columns: 1fr; }} }}
    .subcard {{ background: #0d1527; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }}
    .footer {{ margin-top: 26px; font-size: 0.8rem; color: var(--muted); border-top: 1px solid var(--border); padding-top: 14px; }}
  </style>
</head>
<body>
<div class="wrap">
  <div>
    <span class="pill">HER Hack-Astron #10</span>
    <span class="pill">Spark-X2.6-1.7B-Q4_K_M · CPU Offline</span>
    <span class="pill">SparkACEHarness v0.1.0 (241b2d51)</span>
  </div>
  <h1>AuditGate：100% 绿灯交付的研发决算表，哪几笔错账与跨期假日期静默过了关？</h1>
  <p class="subtitle">点击左侧任意案例，对比原版 SparkACEHarness v0.1.0 与 AuditGate 加固版在同一离线本地模型（<code>Spark-X2.6-1.7B-Q4_K_M</code>，<code>temperature=0</code>，<code>seed=42</code>）上的真实推理、闸门拦截与恢复证据。</p>

  <div class="kpis" id="kpis"></div>

  <div class="tabs">
    <button class="tab active" data-track="controlled_stress">Track 2：受控盲区压力测试（9 错账/假日期 + 3 语义局限）</button>
    <button class="tab" data-track="organic">Track 1：零注入有机实测（12 案例真实 1.7B 自发错误）</button>
  </div>

  <div class="grid">
    <div class="panel">
      <table>
        <thead>
          <tr><th>案例</th><th>组别</th><th>Baseline v0.1.0</th><th>AuditGate 加固</th><th>人工复核召回</th></tr>
        </thead>
        <tbody id="caseTable"></tbody>
      </table>
    </div>
    <div class="panel" id="detailPanel"></div>
  </div>

  <div class="footer" id="metaFooter"></div>
</div>
<script>
const DATA = {embedded};
let activeTrack = 'controlled_stress';
let selectedCase = 'AG-A3';

function statusBadge(rec) {{
  if (rec.finalStrictPass && rec.gateTriggeredCount > 0) return `<span class="badge b-blue">拦截 ${{rec.gateTriggeredCount}}x -> 修复通过</span>`;
  if (rec.finalStrictPass) return `<span class="badge b-green">首轮通过</span>`;
  if (rec.silentEscape) return `<span class="badge b-red">静默放行</span>`;
  return `<span class="badge b-amber">未完全恢复</span>`;
}}

function renderKpis() {{
  const sb = DATA.summary[activeTrack].baseline;
  const sh = DATA.summary[activeTrack].hardened;
  const cards = [
    {{ label: '静默放行率（9机械题故障中）', val: `${{(sb.silentEscapeRate*100).toFixed(1)}}% → ${{(sh.silentEscapeRate*100).toFixed(1)}}%`, sub: `Baseline 漏过 ${{sb.silentEscapes}}/${{sb.initialBrokenMechanical}} · AuditGate 漏过 ${{sh.silentEscapes}}/${{sh.initialBrokenMechanical}}` }},
    {{ label: '机械核查严格通过率（9题）', val: `${{(sb.finalStrictPassRateMechanical*100).toFixed(1)}}% → ${{(sh.finalStrictPassRateMechanical*100).toFixed(1)}}%`, sub: `${{sb.finalStrictPassMechanical}}/9 → ${{sh.finalStrictPassMechanical}}/9（独立求值复核）` }},
    {{ label: '全套 12 题严格通过', val: `${{sb.finalStrictPassAll12}}/12 → ${{sh.finalStrictPassAll12}}/12`, sub: `Group D 人工复核清单平均召回 ${{(sh.groupDHumanReviewAvgRecall*100).toFixed(1)}}%` }},
    {{ label: '中位 CPU 端到端耗时', val: `${{(sb.medianLatencyMs/1000).toFixed(2)}}s → ${{(sh.medianLatencyMs/1000).toFixed(2)}}s`, sub: `无误案例零额外开销；仅在拦截时触发 +1 轮修复` }},
  ];
  document.getElementById('kpis').innerHTML = cards.map(c =>
    `<div class="kpi"><div class="label">${{c.label}}</div><div class="val">${{c.val}}</div><div class="sub">${{c.sub}}</div></div>`
  ).join('');
}}

function renderTable() {{
  const rows = DATA.tracks[activeTrack];
  const byCase = {{}};
  for (const r of rows) {{
    if (!byCase[r.caseId]) byCase[r.caseId] = {{}};
    byCase[r.caseId][r.mode] = r;
  }}
  const ids = Object.keys(byCase);
  if (!byCase[selectedCase]) selectedCase = ids[0];
  document.getElementById('caseTable').innerHTML = ids.map(id => {{
    const b = byCase[id].baseline, h = byCase[id].hardened;
    const rev = h.group === 'D' ? `${{Math.round(h.humanReviewRecall*100)}}% (${{h.humanReviewFlagged.join(',')||'无'}})` : '—';
    return `<tr class="row-item ${{id===selectedCase?'selected':''}}" data-id="${{id}}">
      <td><b>${{id}}</b></td>
      <td>${{h.group}} · ${{h.groupName.slice(0,8)}}</td>
      <td>${{statusBadge(b)}}</td>
      <td>${{statusBadge(h)}}</td>
      <td>${{rev}}</td>
    </tr>`;
  }}).join('');
  document.querySelectorAll('tr.row-item').forEach(tr => tr.addEventListener('click', () => {{
    selectedCase = tr.dataset.id; renderTable(); renderDetail();
  }}));
}}

function esc(s) {{ return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}

function renderDetail() {{
  const rows = DATA.tracks[activeTrack];
  const b = rows.find(r => r.caseId === selectedCase && r.mode === 'baseline');
  const h = rows.find(r => r.caseId === selectedCase && r.mode === 'hardened');
  const g = DATA.gold[selectedCase];
  const turnsHtml = h.turns.map(t => `
    <div class="subcard" style="margin-bottom:8px">
      <div><b>Attempt ${{t.attempt}}</b> · ${{t.latencyMs}} ms · gateContinue=<code>${{t.gateContinue}}</code></div>
      ${{t.gateMessage ? `<pre>${{esc(t.gateMessage)}}</pre>` : '<div style="color:#86efac;font-size:0.82rem">✓ Gate passed on disk</div>'}}
    </div>`).join('');
  document.getElementById('detailPanel').innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
      <div><b style="font-size:1.05rem">${{selectedCase}} · ${{esc(g.grant_code)}}</b> <span class="pill">${{esc(g.group_name)}}</span></div>
      <div style="font-size:0.82rem;color:#93a4c3">基准总额 ¥${{g.grand_total.toLocaleString()}} · 截止日 ${{g.valid_cutoff_date}}</div>
    </div>
    <div class="compare-box" style="margin-top:12px">
      <div class="subcard">
        <div style="font-weight:700;margin-bottom:4px">Baseline v0.1.0</div>
        <div>${{statusBadge(b)}} · ${{b.totalLatencyMs}} ms</div>
        <div style="font-size:0.8rem;color:#93a4c3;margin-top:6px">最终缺陷：${{esc(b.finalDefects.join('；') || '无')}}</div>
      </div>
      <div class="subcard">
        <div style="font-weight:700;margin-bottom:4px">AuditGate 加固版</div>
        <div>${{statusBadge(h)}} · ${{h.totalLatencyMs}} ms</div>
        <div style="font-size:0.8rem;color:#93a4c3;margin-top:6px">最终缺陷：${{esc(h.finalDefects.join('；') || '无')}}</div>
      </div>
    </div>
    <div class="sec-title">AuditGate 闸门拦截与 Spark-X2.6-1.7B 恢复轨迹</div>
    ${{turnsHtml}}
    <div class="sec-title">Spark-X2.6-1.7B 首轮原始输出（截断预览）</div>
    <pre>${{esc(h.turns[0]?.rawSnippet || '')}}</pre>
    ${{g.human_review_expected.length ? `<div class="sec-title">诚实局限声明（待财务人工复核清单）</div>
      <div class="subcard" style="font-size:0.84rem">
        预期需人工复核凭证：<code>${{g.human_review_expected.join(', ')}}</code><br/>
        Spark-X2.6 标记写入 Sheet3：<code>${{h.humanReviewFlagged.join(', ') || '无'}}</code>（召回率 ${{Math.round(h.humanReviewRecall*100)}}%）<br/>
        <span style="color:#fcd34d">注：此类科目错归/拆单/招待违纪在数学公式和单文档日期上均完全自洽，确定性磁盘闸门无法替代人类财务政策裁决，必须由人工复核签字。</span>
      </div>` : ''}}
  `;
}}

document.querySelectorAll('.tab').forEach(btn => btn.addEventListener('click', () => {{
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  activeTrack = btn.dataset.track;
  renderKpis(); renderTable(); renderDetail();
}}));

document.getElementById('metaFooter').innerHTML =
  `复现指纹：Model <code>${{DATA.meta.modelRepo}}/${{DATA.meta.modelFile}}</code> (rev <code>${{DATA.meta.modelRevision.slice(0,12)}}</code>, SHA-256 <code>${{DATA.meta.modelSha256.slice(0,16)}}...</code>) · ` +
  `Runtime <code>XHToken/llama.cpp@${{DATA.meta.llamaCommit.slice(0,8)}}</code> (${{DATA.meta.runtimeFlags}}) · ` +
  `Harness <code>XHToken/spark-ace-harness@${{DATA.meta.harnessCommit.slice(0,8)}}</code> · 生成时间 ${{DATA.meta.generatedAt}}`;

renderKpis(); renderTable(); renderDetail();
</script>
</body>
</html>
"""
    (DOCS / "index.html").write_text(html_doc, encoding="utf-8")


def main() -> None:
    bench, pre_fix, live, gold = load_data()
    fig1_comparison(bench)
    fig2_case_matrix(bench)
    fig3_ablation_and_latency(bench, pre_fix)
    build_html_desk(bench, pre_fix, live, gold)
    print("Generated charts in", ASSETS, "and interactive desk at", DOCS / "index.html")


if __name__ == "__main__":
    main()
