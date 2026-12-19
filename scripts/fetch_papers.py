import html
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import yaml

ARXIV_API = "https://export.arxiv.org/api/query"
NS = {"atom": "http://www.w3.org/2005/Atom"}


def fetch_arxiv(query: str, max_results: int = 5) -> list[dict]:
    params = urllib.parse.urlencode({
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": max_results,
    })
    url = f"{ARXIV_API}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "paper-pulse/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_data = resp.read()

    root = ET.fromstring(xml_data)
    papers = []
    for entry in root.findall("atom:entry", NS):
        title = " ".join((entry.findtext("atom:title", "", NS) or "").split())
        summary = " ".join((entry.findtext("atom:summary", "", NS) or "").split())
        link = (entry.findtext("atom:id", "", NS) or "").strip()
        published = (entry.findtext("atom:published", "", NS) or "")[:10]
        authors = [a.findtext("atom:name", "", NS) for a in entry.findall("atom:author", NS)]
        if title and link:
            papers.append({
                "title": title,
                "summary": summary,
                "link": link,
                "published": published,
                "authors": ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else ""),
            })
    return papers


def render_html(cfg: dict, data: dict[str, list[dict]], updated_at: str) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    title = html.escape(cfg.get("title", "PaperPulse"))
    subtitle = html.escape(cfg.get("subtitle", ""))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <style>
    :root {{ --bg:#0f172a; --card:#1e293b; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --border:#334155; }}
    @media (prefers-color-scheme: light) {{
      :root {{ --bg:#f8fafc; --card:#ffffff; --text:#0f172a; --muted:#475569; --accent:#2563eb; --border:#e2e8f0; }}
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin:0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:var(--bg); color:var(--text); line-height:1.6; }}
    .wrap {{ max-width: 960px; margin: 0 auto; padding: 36px 20px 64px; }}
    h1 {{ margin:0 0 6px; font-size: 2rem; }}
    .sub {{ color:var(--muted); margin:0 0 24px; }}
    .controls {{ display:flex; flex-wrap:wrap; gap:10px; margin-bottom:24px; align-items:center; }}
    input {{ flex:1; min-width:220px; padding:10px 14px; border-radius:10px; border:1px solid var(--border); background:var(--card); color:var(--text); }}
    .chip {{ padding:7px 14px; border-radius:999px; border:1px solid var(--border); background:var(--card); color:var(--text); cursor:pointer; font-size:0.9rem; }}
    .chip.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:18px 20px; margin-bottom:14px; }}
    .card h3 {{ margin:0 0 6px; font-size:1.08rem; }}
    .card a {{ color:var(--accent); text-decoration:none; }}
    .meta {{ color:var(--muted); font-size:0.86rem; margin-bottom:8px; }}
    .sum {{ margin:0; font-size:0.94rem; }}
    .footer {{ color:var(--muted); font-size:0.84rem; margin-top:28px; text-align:center; }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>{title}</h1>
    <p class="sub">{subtitle} · Updated {updated_at} UTC</p>
    <div class="controls">
      <input id="q" type="search" placeholder="Search title, author, or abstract..." />
      <div id="chips"></div>
    </div>
    <div id="list"></div>
    <p class="footer">Powered by PaperPulse & GitHub Actions</p>
  </div>
  <script>
    const DATA = {payload};
    const topics = ["All", ...Object.keys(DATA)];
    let active = "All";
    const chips = document.getElementById("chips");
    const list = document.getElementById("list");
    const q = document.getElementById("q");

    function drawChips() {{
      chips.innerHTML = "";
      topics.forEach(t => {{
        const b = document.createElement("button");
        b.className = "chip" + (t === active ? " active" : "");
        b.textContent = t;
        b.onclick = () => {{ active = t; drawChips(); drawList(); }};
        chips.appendChild(b);
      }});
    }}

    function drawList() {{
      const kw = q.value.trim().toLowerCase();
      let items = [];
      Object.entries(DATA).forEach(([topic, arr]) => {{
        if (active !== "All" && topic !== active) return;
        arr.forEach(p => {{
          if (!kw || (p.title + p.summary + p.authors).toLowerCase().includes(kw)) {{
            items.push({{ ...p, topic }});
          }}
        }});
      }});
      list.innerHTML = items.length ? items.map(p => `
        <div class="card">
          <h3><a href="${{p.link}}" target="_blank" rel="noopener">${{p.title}}</a></h3>
          <div class="meta">${{p.topic}} · ${{p.published}} · ${{p.authors}}</div>
          <p class="sum">${{p.summary.slice(0, 360)}}${{p.summary.length > 360 ? "..." : ""}}</p>
        </div>
      `).join("") : "<p class='sub'>No matching papers.</p>";
    }}
    q.oninput = drawList;
    drawChips();
    drawList();
  </script>
</body>
</html>"""


def render_readme_section(data: dict[str, list[dict]], updated_at: str) -> str:
    lines = [f"<!-- PAPERS:START -->", f"_Last updated: {updated_at} UTC_\n"]
    for topic, papers in data.items():
        lines.append(f"### {topic}")
        for p in papers:
            lines.append(f"- **[{p['title']}]({p['link']})** — *{p['authors']}* ({p['published']})")
        lines.append("")
    lines.append("<!-- PAPERS:END -->")
    return "\n".join(lines)


def main() -> None:
    cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    max_n = int(cfg.get("max_papers_per_topic", 5))
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    all_data: dict[str, list[dict]] = {}
    for item in cfg.get("topics", []):
        name = item["name"]
        query = item["query"]
        all_data[name] = fetch_arxiv(query, max_results=max_n)

    Path("docs").mkdir(exist_ok=True)
    Path("docs/index.html").write_text(render_html(cfg, all_data, updated_at), encoding="utf-8")

    readme_path = Path("README.md")
    if readme_path.exists():
        text = readme_path.read_text(encoding="utf-8")
        section = render_readme_section(all_data, updated_at)
        if "<!-- PAPERS:START -->" in text and "<!-- PAPERS:END -->" in text:
            start = text.index("<!-- PAPERS:START -->")
            end = text.index("<!-- PAPERS:END -->") + len("<!-- PAPERS:END -->")
            text = text[:start] + section + text[end:]
            readme_path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
