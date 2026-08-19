from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from datetime import datetime
from html import escape
from pathlib import Path

from camera_mcp.service import CameraApplicationService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="通过 GenICam 周期性记录设备温度并生成 HTML 曲线。")
    parser.add_argument("--backend", default="xof", help="相机后端，默认 xof。")
    parser.add_argument("--index", type=int, default=0, help="相机索引，默认 0。")
    parser.add_argument("--node", default="DeviceTemperature", help="温度节点名。")
    parser.add_argument("--samples", type=int, default=60, help="采样次数，默认 60。")
    parser.add_argument("--interval", type=float, default=1.0, help="采样间隔秒数，默认 1.0。")
    parser.add_argument("--session-id", default="temperature_monitor", help="内部会话 ID。")
    parser.add_argument("--output-dir", default="diagnostics", help="HTML 输出目录。")
    return parser.parse_args()


def build_chart_html(
    samples: list[dict],
    node_name: str,
    started_at: datetime,
    ended_at: datetime,
) -> str:
    valid_values = [item["temperature_c"] for item in samples if item["temperature_c"] is not None]
    min_temp = min(valid_values) if valid_values else None
    max_temp = max(valid_values) if valid_values else None
    avg_temp = statistics.fmean(valid_values) if valid_values else None

    chart_width = 960
    chart_height = 420
    margin_left = 64
    margin_right = 24
    margin_top = 28
    margin_bottom = 56
    plot_width = chart_width - margin_left - margin_right
    plot_height = chart_height - margin_top - margin_bottom

    if valid_values:
        y_min = math.floor((min_temp - 0.2) * 10) / 10
        y_max = math.ceil((max_temp + 0.2) * 10) / 10
        if y_min == y_max:
            y_min -= 0.5
            y_max += 0.5
    else:
        y_min, y_max = 0, 1

    def x_of(item: dict) -> float:
        if len(samples) <= 1:
            return margin_left
        return margin_left + (item["index"] - 1) * plot_width / (len(samples) - 1)

    def y_of(value: float) -> float:
        return margin_top + (y_max - value) * plot_height / (y_max - y_min)

    y_ticks = []
    for tick_index in range(5):
        value = y_min + (y_max - y_min) * tick_index / 4
        y_ticks.append((value, y_of(value)))

    x_ticks = []
    for second in [0, 15, 30, 45, max(0, len(samples) - 1)]:
        if samples:
            item = samples[min(second, len(samples) - 1)]
            x_ticks.append((item["elapsed_seconds"], x_of(item)))

    polyline = " ".join(
        f"{x_of(item):.2f},{y_of(item['temperature_c']):.2f}"
        for item in samples
        if item["temperature_c"] is not None
    )

    points_html = "".join(
        (
            f"<circle cx=\"{x_of(item):.2f}\" cy=\"{y_of(item['temperature_c']):.2f}\" "
            f"r=\"3\" class=\"dot\"><title>第 {item['index']} 次："
            f"{item['temperature_c']:.3f} °C</title></circle>"
        )
        for item in samples
        if item["temperature_c"] is not None
    )

    rows = []
    for item in samples:
        temp_text = "" if item["temperature_c"] is None else f"{item['temperature_c']:.3f}"
        rows.append(
            "<tr>"
            f"<td>{item['index']}</td>"
            f"<td>{escape(item['timestamp'])}</td>"
            f"<td>{item['elapsed_seconds']:.3f}</td>"
            f"<td>{temp_text}</td>"
            f"<td class=\"error\">{escape(item['error'] or '')}</td>"
            "</tr>"
        )

    metric_items = [
        ("采样点数", str(len(samples))),
        ("有效点数", str(len(valid_values))),
        ("最低温度", "无数据" if min_temp is None else f"{min_temp:.2f} °C"),
        ("最高温度", "无数据" if max_temp is None else f"{max_temp:.2f} °C"),
        ("平均温度", "无数据" if avg_temp is None else f"{avg_temp:.2f} °C"),
    ]
    metrics_html = "".join(
        f"<div class=\"metric\"><span>{escape(label)}</span><strong>{escape(value)}</strong></div>"
        for label, value in metric_items
    )
    grid_html = "".join(
        (
            f"<line x1=\"{margin_left}\" y1=\"{y:.2f}\" "
            f"x2=\"{margin_left + plot_width}\" y2=\"{y:.2f}\" class=\"grid\" />"
            f"<text x=\"12\" y=\"{y + 4:.2f}\" class=\"label\">{value:.2f}</text>"
        )
        for value, y in y_ticks
    )
    x_axis_html = "".join(
        (
            f"<line x1=\"{x:.2f}\" y1=\"{margin_top + plot_height}\" "
            f"x2=\"{x:.2f}\" y2=\"{margin_top + plot_height + 6}\" class=\"axis\" />"
            f"<text x=\"{x - 18:.2f}\" y=\"{margin_top + plot_height + 28}\" "
            f"class=\"label\">{second:.0f}s</text>"
        )
        for second, x in x_ticks
    )
    raw_json = json.dumps(samples, ensure_ascii=False, indent=2)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>设备温度监测曲线</title>
<style>
:root {{
  color-scheme: light;
  --bg: #f6f7f9;
  --panel: #ffffff;
  --ink: #18202a;
  --muted: #627084;
  --line: #d8dee8;
  --accent: #137c72;
  --accent-strong: #0c5f57;
  --warn: #b45309;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
  background: var(--bg);
  color: var(--ink);
}}
main {{ max-width: 1120px; margin: 0 auto; padding: 28px 20px 40px; }}
h1 {{ margin: 0 0 8px; font-size: 28px; font-weight: 700; }}
h2 {{ margin: 0 0 12px; font-size: 18px; }}
.meta {{ margin: 0 0 22px; color: var(--muted); line-height: 1.7; }}
.metrics {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-bottom: 18px; }}
.metric {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; }}
.metric span {{ display: block; color: var(--muted); font-size: 13px; margin-bottom: 6px; }}
.metric strong {{ display: block; font-size: 19px; }}
.section {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 18px; margin-top: 16px; }}
.chart-wrap {{ overflow-x: auto; }}
svg {{ width: 100%; min-width: 760px; height: auto; display: block; }}
.axis {{ stroke: #6b7280; stroke-width: 1; }}
.grid {{ stroke: #e6ebf2; stroke-width: 1; }}
.curve {{ fill: none; stroke: var(--accent); stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }}
.dot {{ fill: var(--accent-strong); }}
.label {{ fill: var(--muted); font-size: 13px; }}
.chart-title {{ fill: var(--ink); font-size: 16px; font-weight: 700; }}
table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
th, td {{ border-bottom: 1px solid var(--line); padding: 9px 8px; text-align: left; }}
th {{ color: var(--muted); font-weight: 600; background: #fafbfc; }}
.error {{ color: var(--warn); }}
pre {{ white-space: pre-wrap; word-break: break-word; background: #101828; color: #e5e7eb; border-radius: 8px; padding: 14px; overflow: auto; }}
@media (max-width: 760px) {{
  main {{ padding: 20px 12px 28px; }}
  .metrics {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  h1 {{ font-size: 22px; }}
}}
</style>
</head>
<body>
<main>
  <h1>设备温度监测曲线</h1>
  <p class="meta">节点：{escape(node_name)}；采样间隔：1 秒；开始时间：{escape(started_at.isoformat(timespec="seconds"))}；结束时间：{escape(ended_at.isoformat(timespec="seconds"))}</p>
  <div class="metrics">{metrics_html}</div>
  <section class="section chart-wrap">
    <svg viewBox="0 0 {chart_width} {chart_height}" role="img" aria-label="设备温度曲线">
      <text x="{margin_left}" y="18" class="chart-title">温度变化，单位 °C</text>
      <line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_height}" class="axis" />
      <line x1="{margin_left}" y1="{margin_top + plot_height}" x2="{margin_left + plot_width}" y2="{margin_top + plot_height}" class="axis" />
      {grid_html}
      {x_axis_html}
      <polyline points="{polyline}" class="curve" />
      {points_html}
      <text x="{margin_left + plot_width / 2 - 36:.2f}" y="{chart_height - 10}" class="label">采样时间</text>
    </svg>
  </section>
  <section class="section">
    <h2>采样明细</h2>
    <table>
      <thead><tr><th>序号</th><th>时间</th><th>相对秒</th><th>温度 °C</th><th>错误</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </section>
  <section class="section">
    <h2>原始数据</h2>
    <pre>{escape(raw_json)}</pre>
  </section>
</main>
</body>
</html>
"""


def main() -> None:
    args = parse_args()
    root_dir = Path(__file__).resolve().parents[1]
    service = CameraApplicationService(root_dir)
    samples: list[dict] = []
    started_at = datetime.now()
    start_monotonic = time.monotonic()

    try:
        status = service.open_camera(index=args.index, backend=args.backend, session_id=args.session_id)
        device_name = status.current_device.model_name if status.current_device else ""
        print(f"已打开相机：{device_name}")

        for index in range(args.samples):
            target_time = start_monotonic + index * args.interval
            now = time.monotonic()
            if now < target_time:
                time.sleep(target_time - now)

            timestamp = datetime.now()
            elapsed = time.monotonic() - start_monotonic
            try:
                value = float(service.get_node(args.node, session_id=args.session_id).value)
                error = None
                print(f"{index + 1:02d}/{args.samples}  {timestamp.strftime('%H:%M:%S')}  {value:.2f} °C")
            except Exception as exc:
                value = None
                error = str(exc)
                print(f"{index + 1:02d}/{args.samples}  {timestamp.strftime('%H:%M:%S')}  读取失败：{error}")

            samples.append(
                {
                    "index": index + 1,
                    "timestamp": timestamp.isoformat(timespec="seconds"),
                    "elapsed_seconds": round(elapsed, 3),
                    "temperature_c": value,
                    "error": error,
                }
            )
    finally:
        service.shutdown()

    ended_at = datetime.now()
    html = build_chart_html(samples, args.node, started_at, ended_at)
    output_dir = root_dir / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"temperature_monitor_{started_at.strftime('%Y%m%d_%H%M%S')}.html"
    output_path.write_text(html, encoding="utf-8")
    print(f"HTML 已生成：{output_path.resolve()}")


if __name__ == "__main__":
    main()
