import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ARXIV_API = "https://export.arxiv.org/api/query"
BIORXIV_API = "https://api.biorxiv.org/details"
PUBMED_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

NS = {"atom": "http://www.w3.org/2005/Atom"}
HEADERS = {"User-Agent": "paper-pulse/4.0"}


def extract_keywords(query: str) -> list[str]:
    """Extract keywords from an arXiv-style query for local & PubMed matching."""
    quoted = re.findall(r'"([^"]+)"', query)
    if quoted:
        return [k.strip() for k in quoted if len(k.strip()) >= 2]
    cleaned = re.sub(r"\b(all|ti|abs|cat|AND|OR|NOT)\b:?", " ", query, flags=re.IGNORECASE)
    return [w.strip() for w in re.split(r"[^a-zA-Z0-9\-]+", cleaned) if len(w.strip()) >= 3]


def classify_journal(journal: str) -> str:
    j = (journal or "").strip().lower()
    if j == "nature" or j.startswith("nature "):
        return "Nature"
    if j == "science" or j.startswith("science "):
        return "Science"
    if j == "cell" or j.startswith("cell "):
        return "Cell"
    return "PubMed"


def fetch_arxiv(query: str, cutoff_date: str, max_results: int = 50) -> list[dict]:
    params = urllib.parse.urlencode({
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": max_results,
    })
    req = urllib.request.Request(f"{ARXIV_API}?{params}", headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_data = resp.read()
    except Exception as exc:
        print(f"[arXiv] skipped: {exc}")
        return []

    root = ET.fromstring(xml_data)
    papers = []
    for entry in root.findall("atom:entry", NS):
        published = (entry.findtext("atom:published", "", NS) or "")[:10]
        if published and published < cutoff_date:
            continue
        title = " ".join((entry.findtext("atom:title", "", NS) or "").split())
        summary = " ".join((entry.findtext("atom:summary", "", NS) or "").split())
        link = (entry.findtext("atom:id", "", NS) or "").strip()
        pdf_link = link.replace("/abs/", "/pdf/") if "/abs/" in link else link
        authors = [a.findtext("atom:name", "", NS) for a in entry.findall("atom:author", NS)]
        if title and link:
            papers.append({
                "title": title,
                "summary": summary,
                "link": link,
                "pdf": pdf_link,
                "published": published,
                "authors": ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else ""),
                "source": "arXiv",
                "journal": "arXiv",
            })
    return papers


def fetch_pubmed(keywords: list[str], start_date: str, end_date: str, max_results: int = 20) -> list[dict]:
    if not keywords:
        return []
    term_query = " OR ".join(f'"{k}"[Title/Abstract]' for k in keywords[:5])
    mindate = start_date.replace("-", "/")
    maxdate = end_date.replace("-", "/")

    search_params = urllib.parse.urlencode({
        "db": "pubmed",
        "term": f"({term_query})",
        "datetype": "pdat",
        "mindate": mindate,
        "maxdate": maxdate,
        "retmax": max_results,
        "sort": "pub_date",
        "retmode": "json",
    })
    try:
        req = urllib.request.Request(f"{PUBMED_ESEARCH}?{search_params}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            ids = json.loads(resp.read().decode("utf-8")).get("esearchresult", {}).get("idlist", [])
    except Exception as exc:
        print(f"[PubMed] esearch skipped: {exc}")
        return []

    if not ids:
        return []

    time.sleep(0.35)
    fetch_params = urllib.parse.urlencode({
        "db": "pubmed",
        "id": ",".join(ids),
        "retmode": "xml",
    })
    try:
        req = urllib.request.Request(f"{PUBMED_EFETCH}?{fetch_params}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_data = resp.read()
    except Exception as exc:
        print(f"[PubMed] efetch skipped: {exc}")
        return []

    root = ET.fromstring(xml_data)
    papers = []
    for art in root.findall(".//PubmedArticle"):
        pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
        title_el = art.find(".//Article/ArticleTitle")
        title = " ".join("".join(title_el.itertext()).split()) if title_el is not None else ""
        if not pmid or not title:
            continue

        abstract_parts = []
        for ab in art.findall(".//Article/Abstract/AbstractText"):
            abstract_parts.append("".join(ab.itertext()).strip())
        summary = " ".join(" ".join(abstract_parts).split()) or "No abstract available on PubMed."

        journal = (art.findtext(".//Article/Journal/ISOAbbreviation")
                   or art.findtext(".//Article/Journal/Title")
                   or "PubMed").strip()
        journal_full = (art.findtext(".//Article/Journal/Title") or journal).strip()
        source = classify_journal(journal_full)

        year = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Year") or end_date[:4]).strip()
        month_raw = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Month") or "").strip()
        day = (art.findtext(".//Article/Journal/JournalIssue/PubDate/Day") or "01").strip()
        month_map = {
            "jan": "01", "feb": "02", "mar": "03", "apr": "04", "may": "05", "jun": "06",
            "jul": "07", "aug": "08", "sep": "09", "oct": "10", "nov": "11", "dec": "12",
        }
        month = month_map.get(month_raw[:3].lower(), month_raw.zfill(2) if month_raw.isdigit() else end_date[5:7])
        published = f"{year}-{month}-{day.zfill(2) if day.isdigit() else '01'}"

        authors = []
        for au in art.findall(".//Article/AuthorList/Author"):
            fn = (au.findtext("ForeName") or "").strip()
            ln = (au.findtext("LastName") or "").strip()
            if fn or ln:
                authors.append(f"{fn} {ln}".strip())
        author_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")

        doi = ""
        for aid in art.findall(".//PubmedData/ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "doi" and aid.text:
                doi = aid.text.strip()
                break

        link = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        pdf_link = f"https://doi.org/{doi}" if doi else link

        papers.append({
            "title": title,
            "summary": summary,
            "link": link,
            "pdf": pdf_link,
            "published": published,
            "authors": author_str or "PubMed Authors",
            "source": source,
            "journal": journal_full,
        })
    return papers


def fetch_rxiv_pool(server: str, start_date: str, end_date: str, max_pages: int = 3) -> list[dict]:
    pool: list[dict] = []
    for page in range(max_pages):
        cursor = page * 100
        url = f"{BIORXIV_API}/{server}/{start_date}/{end_date}/{cursor}"
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            print(f"[{server}] page {page} skipped: {exc}")
            break

        batch = payload.get("collection", []) or []
        if not batch:
            break
        for item in batch:
            doi = (item.get("doi") or "").strip()
            title = " ".join((item.get("title") or "").split())
            abstract = " ".join((item.get("abstract") or "").split())
            authors_raw = (item.get("authors") or "").strip()
            author_list = [a.strip() for a in authors_raw.split(";") if a.strip()]
            authors = ", ".join(author_list[:3]) + (" et al." if len(author_list) > 3 else "")
            date = (item.get("date") or "")[:10]
            version = item.get("version") or "1"
            if doi and title:
                base_url = f"https://www.{server}.org/content/{doi}v{version}"
                pool.append({
                    "title": title,
                    "summary": abstract,
                    "link": base_url,
                    "pdf": f"{base_url}.full.pdf",
                    "published": date,
                    "authors": authors or "Unknown authors",
                    "source": "bioRxiv" if server == "biorxiv" else "medRxiv",
                    "journal": "bioRxiv" if server == "biorxiv" else "medRxiv",
                })
        if len(batch) < 100:
            break
    print(f"[{server}] loaded {len(pool)} recent preprints ({start_date} to {end_date})")
    return pool


def match_rxiv(pool: list[dict], keywords: list[str], limit: int) -> list[dict]:
    if not keywords or not pool:
        return []
    patterns = [re.compile(r"\b" + re.escape(k) + r"\b", re.IGNORECASE) for k in keywords]
    hits = []
    for p in pool:
        haystack = f"{p['title']} {p['summary']}"
        if any(pat.search(haystack) for pat in patterns):
            hits.append(p)
            if len(hits) >= limit:
                break
    return hits


def dedupe_and_sort(papers: list[dict], limit: int) -> list[dict]:
    seen = set()
    unique = []
    priority = {"Nature": 0, "Science": 1, "Cell": 2, "PubMed": 3, "bioRxiv": 4, "medRxiv": 5, "arXiv": 6}
    for p in papers:
        key = re.sub(r"[^a-z0-9]+", "", p["title"].lower())
        if key and key not in seen:
            seen.add(key)
            unique.append(p)
    unique.sort(key=lambda x: (priority.get(x.get("source", ""), 9), -(int(x.get("published", "0000-00-00").replace("-", "") or 0))))
    return unique[:limit]


def render_html(cfg: dict, data: dict[str, list[dict]], updated_at: str, days_lookback: int) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    title = html.escape(cfg.get("title", "PaperPulse"))
    subtitle = html.escape(cfg.get("subtitle", "Your automated daily research radar."))
    total_papers = sum(len(v) for v in data.values())
    total_topics = len(data)
    cns_count = sum(1 for arr in data.values() for p in arr if p.get("source") in ("Nature", "Science", "Cell"))
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — {days_lookback}-Day Research Radar</title>
  <style>
    :root, [data-theme="dark"] {{
      --bg: #0b1120; --surface: #111827; --card: #162033; --text: #f1f5f9;
      --muted: #94a3b8; --accent: #38bdf8; --accent-soft: rgba(56,189,248,0.14);
      --border: #243044; --shadow: 0 10px 30px rgba(0,0,0,0.28);
    }}
    [data-theme="light"] {{
      --bg: #f8fafc; --surface: #ffffff; --card: #ffffff; --text: #0f172a;
      --muted: #64748b; --accent: #2563eb; --accent-soft: rgba(37,99,235,0.09);
      --border: #e2e8f0; --shadow: 0 8px 24px rgba(15,23,42,0.06);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.6;
      transition: background 0.2s, color 0.2s;
    }}
    .hero {{
      background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 58%, #0284c7 100%);
      color: #fff; padding: 36px 20px 44px;
    }}
    .hero-inner, .wrap {{ max-width: 1040px; margin: 0 auto; }}
    .topbar {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
    .brand {{ display: flex; align-items: center; gap: 10px; }}
    .badge {{
      display: inline-block; font-size: 0.72rem; font-weight: 700; padding: 3px 9px;
      border-radius: 999px; background: rgba(255,255,255,0.2); letter-spacing: 0.03em;
    }}
    h1 {{ margin: 0; font-size: 2.1rem; letter-spacing: -0.02em; }}
    .sub {{ margin: 10px 0 0; opacity: 0.9; font-size: 0.98rem; }}
    .top-actions {{ display: flex; gap: 8px; align-items: center; }}
    .btn {{
      border: 1px solid rgba(255,255,255,0.28); background: rgba(255,255,255,0.12);
      color: #fff; padding: 7px 13px; border-radius: 9px; font-size: 0.85rem;
      font-weight: 500; cursor: pointer; text-decoration: none;
    }}
    .btn:hover {{ background: rgba(255,255,255,0.22); }}
    .stats {{ display: flex; gap: 12px; flex-wrap: wrap; margin-top: 22px; }}
    .stat {{
      background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.18);
      padding: 8px 14px; border-radius: 10px; font-size: 0.84rem;
    }}
    .wrap {{ padding: 24px 20px 64px; margin-top: -20px; }}
    .toolbar {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      padding: 16px; box-shadow: var(--shadow); margin-bottom: 22px;
    }}
    .search-row {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }}
    input[type="search"] {{
      flex: 1; min-width: 220px; padding: 11px 15px; border-radius: 10px;
      border: 1px solid var(--border); background: var(--bg); color: var(--text);
      font-size: 0.95rem; outline: none;
    }}
    input[type="search"]:focus {{ border-color: var(--accent); }}
    .src-group {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .src-btn {{
      padding: 6px 11px; border-radius: 9px; border: 1px solid var(--border);
      background: var(--bg); color: var(--text); cursor: pointer; font-size: 0.8rem; font-weight: 600;
    }}
    .src-btn.active {{ background: #0ea5e9; color: #fff; border-color: #0ea5e9; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 7px; margin-top: 12px; max-height: 160px; overflow-y: auto; }}
    .chip {{
      padding: 5px 12px; border-radius: 999px; border: 1px solid var(--border);
      background: var(--bg); color: var(--text); cursor: pointer; font-size: 0.82rem; font-weight: 500;
    }}
    .chip.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
    .result-info {{ color: var(--muted); font-size: 0.84rem; margin: 0 0 12px 4px; }}
    .card {{
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px; margin-bottom: 14px; transition: transform 0.15s, border-color 0.15s;
    }}
    .card:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
    .card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }}
    .card h3 {{ margin: 0; font-size: 1.06rem; line-height: 1.45; flex: 1; min-width: 220px; }}
    .card h3 a {{ color: var(--text); text-decoration: none; }}
    .card h3 a:hover {{ color: var(--accent); }}
    .tags {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .tag {{
      white-space: nowrap; font-size: 0.72rem; font-weight: 600; color: var(--accent);
      background: var(--accent-soft); padding: 3px 9px; border-radius: 6px;
    }}
    .src-tag {{ white-space: nowrap; font-size: 0.72rem; font-weight: 700; padding: 3px 9px; border-radius: 6px; color: #fff; }}
    .src-Nature {{ background: linear-gradient(90deg, #b91c1c, #ea580c); }}
    .src-Science {{ background: linear-gradient(90deg, #1d4ed8, #2563eb); }}
    .src-Cell {{ background: linear-gradient(90deg, #047857, #059669); }}
    .src-PubMed {{ background: #334155; }}
    .src-arXiv {{ background: #991b1b; }}
    .src-bioRxiv {{ background: #0f766e; }}
    .src-medRxiv {{ background: #6d28d9; }}
    .meta {{ color: var(--muted); font-size: 0.84rem; margin: 8px 0 10px; }}
    .sum {{ margin: 0; font-size: 0.92rem; color: var(--muted); }}
    .card-foot {{ margin-top: 14px; display: flex; gap: 10px; flex-wrap: wrap; }}
    .link-btn {{
      font-size: 0.8rem; font-weight: 600; padding: 5px 11px; border-radius: 7px;
      text-decoration: none; border: 1px solid var(--border); color: var(--text);
    }}
    .link-btn.primary {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
    .footer {{ color: var(--muted); font-size: 0.84rem; text-align: center; margin-top: 32px; }}
    .footer a {{ color: var(--accent); text-decoration: none; }}
  </style>
</head>
<body>
  <header class="hero">
    <div class="hero-inner">
      <div class="topbar">
        <div class="brand">
          <h1>{title}</h1>
          <span class="badge">LAST {days_lookback} DAYS</span>
        </div>
        <div class="top-actions">
          <a class="btn" href="https://github.com/zongsheng744-cyber/paper-pulse/generate" target="_blank" rel="noopener">🚀 Use Template</a>
          <button class="btn" id="themeBtn" type="button">☀️ Light</button>
        </div>
      </div>
      <p class="sub">{subtitle}</p>
      <div class="stats">
        <div class="stat">📄 <strong>{total_papers}</strong> Papers</div>
        <div class="stat">⭐ <strong>{cns_count}</strong> Nature / Science / Cell</div>
        <div class="stat">🏷️ <strong>{total_topics}</strong> Topics</div>
        <div class="stat">🕒 Updated <strong>{updated_at} UTC</strong></div>
      </div>
    </div>
  </header>

  <main class="wrap">
    <section class="toolbar">
      <div class="search-row">
        <input id="q" type="search" placeholder="Search title, journal, author, or abstract... (press / to focus)" />
        <div class="src-group" id="srcGroup"></div>
      </div>
      <div class="chips" id="chips"></div>
    </section>
    <p class="result-info" id="info"></p>
    <div id="list"></div>
    <p class="footer">Powered by <a href="https://github.com/zongsheng744-cyber/paper-pulse" target="_blank" rel="noopener">PaperPulse</a> · arXiv · bioRxiv · medRxiv · PubMed (incl. Nature / Science / Cell)</p>
  </main>

  <script>
    const DATA = {payload};
    const root = document.documentElement;
    const themeBtn = document.getElementById("themeBtn");
    const savedTheme = localStorage.getItem("pp-theme") || "dark";
    root.setAttribute("data-theme", savedTheme);
    themeBtn.textContent = savedTheme === "dark" ? "☀️ Light" : "🌙 Dark";
    themeBtn.onclick = () => {{
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      localStorage.setItem("pp-theme", next);
      themeBtn.textContent = next === "dark" ? "☀️ Light" : "🌙 Dark";
    }};

    const sources = ["All", "CNS", "Nature", "Science", "Cell", "PubMed", "bioRxiv", "medRxiv", "arXiv"];
    const allCount = Object.values(DATA).reduce((s, a) => s + a.length, 0);
    const topics = [["All", allCount], ...Object.entries(DATA).map(([k, v]) => [k, v.length])];
    let activeTopic = "All";
    let activeSrc = "All";
    const srcGroup = document.getElementById("srcGroup");
    const chips = document.getElementById("chips");
    const list = document.getElementById("list");
    const info = document.getElementById("info");
    const q = document.getElementById("q");

    function matchSource(src) {{
      if (activeSrc === "All") return true;
      if (activeSrc === "CNS") return ["Nature", "Science", "Cell"].includes(src);
      return src === activeSrc;
    }}

    function drawSources() {{
      srcGroup.innerHTML = "";
      sources.forEach(s => {{
        const b = document.createElement("button");
        b.className = "src-btn" + (s === activeSrc ? " active" : "");
        b.textContent = s === "CNS" ? "⭐ CNS" : s;
        b.onclick = () => {{ activeSrc = s; drawSources(); drawList(); }};
        srcGroup.appendChild(b);
      }});
    }}

    function drawChips() {{
      chips.innerHTML = "";
      topics.forEach(([t, count]) => {{
        const b = document.createElement("button");
        b.className = "chip" + (t === activeTopic ? " active" : "");
        b.textContent = `${{t}} (${{count}})`;
        b.onclick = () => {{ activeTopic = t; drawChips(); drawList(); }};
        chips.appendChild(b);
      }});
    }}

    function drawList() {{
      const kw = q.value.trim().toLowerCase();
      let items = [];
      Object.entries(DATA).forEach(([topic, arr]) => {{
        if (activeTopic !== "All" && topic !== activeTopic) return;
        arr.forEach(p => {{
          if (!matchSource(p.source)) return;
          if (!kw || (p.title + p.summary + p.authors + (p.journal || "")).toLowerCase().includes(kw)) {{
            items.push({{ ...p, topic }});
          }}
        }});
      }});
      info.textContent = `Showing ${{items.length}} paper${{items.length === 1 ? "" : "s"}}`;
      list.innerHTML = items.length ? items.map(p => `
        <article class="card">
          <div class="card-head">
            <h3><a href="${{p.link}}" target="_blank" rel="noopener">${{p.title}}</a></h3>
            <div class="tags">
              <span class="src-tag src-${{p.source}}">${{p.source}}</span>
              <span class="tag">${{p.topic}}</span>
            </div>
          </div>
          <div class="meta">📅 ${{p.published}} · 🏛️ ${{p.journal || p.source}} · ✍️ ${{p.authors}}</div>
          <p class="sum">${{p.summary.slice(0, 320)}}${{p.summary.length > 320 ? "..." : ""}}</p>
          <div class="card-foot">
            <a class="link-btn primary" href="${{p.pdf}}" target="_blank" rel="noopener">📄 Read Paper</a>
            <a class="link-btn" href="${{p.link}}" target="_blank" rel="noopener">Abstract →</a>
          </div>
        </article>
      `).join("") : "<p class='sub' style='color:var(--muted);text-align:center;'>No matching papers in this window.</p>";
    }}

    document.addEventListener("keydown", (e) => {{
      if (e.key === "/" && document.activeElement !== q) {{
        e.preventDefault();
        q.focus();
      }}
    }});
    q.oninput = drawList;
    drawSources();
    drawChips();
    drawList();
  </script>
</body>
</html>"""


def render_readme_section(data: dict[str, list[dict]], updated_at: str, days_lookback: int) -> str:
    total = sum(len(v) for v in data.values())
    cns = sum(1 for arr in data.values() for p in arr if p.get("source") in ("Nature", "Science", "Cell"))
    lines = [
        "<!-- PAPERS:START -->",
        f"_Last updated: {updated_at} UTC · **{total}** papers (**{cns}** in Nature / Science / Cell families) from the last {days_lookback} days across **arXiv, bioRxiv, medRxiv & PubMed**. Explore all papers on [Live Demo](https://zongsheng744-cyber.github.io/paper-pulse/)._\n",
    ]
    for topic, papers in data.items():
        if not papers:
            continue
        lines.append(f"### {topic} ({len(papers)})")
        for p in papers[:5]:
            lines.append(f"- `[{p['source']}]` **[{p['title']}]({p['link']})** — *{p['authors']}* ({p['published']})")
        if len(papers) > 5:
            lines.append(f"- _...and {len(papers) - 5} more on [Live Demo](https://zongsheng744-cyber.github.io/paper-pulse/)._")
        lines.append("")
    lines.append("<!-- PAPERS:END -->")
    return "\n".join(lines)


def main() -> None:
    cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    max_n = int(cfg.get("max_papers_per_topic", 50))
    days_lookback = int(cfg.get("days_lookback", 7))

    now = datetime.now(timezone.utc)
    end_date = now.strftime("%Y-%m-%d")
    start_date = (now - timedelta(days=days_lookback)).strftime("%Y-%m-%d")
    updated_at = now.strftime("%Y-%m-%d %H:%M")

    # Fetch bioRxiv and medRxiv recent pools once for fast local keyword matching
    rxiv_pool = fetch_rxiv_pool("biorxiv", start_date, end_date, max_pages=3)
    rxiv_pool.extend(fetch_rxiv_pool("medrxiv", start_date, end_date, max_pages=3))

    all_data: dict[str, list[dict]] = {}
    for item in cfg.get("topics", []):
        name = item["name"]
        query = item["query"]
        keywords = extract_keywords(query)

        arxiv_hits = fetch_arxiv(query, start_date, max_results=max_n)
        rxiv_hits = match_rxiv(rxiv_pool, keywords, limit=max_n)
        pubmed_hits = fetch_pubmed(keywords, start_date, end_date, max_results=min(max_n, 20))
        time.sleep(0.35)

        combined = dedupe_and_sort(pubmed_hits + rxiv_hits + arxiv_hits, limit=max_n)
        all_data[name] = combined
        print(f"[topic] {name}: {len(combined)} papers (PubMed/CNS={len(pubmed_hits)}, bioRxiv/medRxiv={len(rxiv_hits)}, arXiv={len(arxiv_hits)})")

    Path("docs").mkdir(exist_ok=True)
    Path("docs/index.html").write_text(
        render_html(cfg, all_data, updated_at, days_lookback),
        encoding="utf-8",
    )

    readme_path = Path("README.md")
    if readme_path.exists():
        text = readme_path.read_text(encoding="utf-8")
        section = render_readme_section(all_data, updated_at, days_lookback)
        if "<!-- PAPERS:START -->" in text and "<!-- PAPERS:END -->" in text:
            start = text.index("<!-- PAPERS:START -->")
            end = text.index("<!-- PAPERS:END -->") + len("<!-- PAPERS:END -->")
            text = text[:start] + section + text[end:]
            readme_path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
