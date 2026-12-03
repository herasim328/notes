#!/usr/bin/env python3
"""Сборка журнала: content/*.md -> index.html, p/<slug>.html, feed.xml.

Только стандартная библиотека. Никаких внешних зависимостей — сборка
должна работать и через год на голом python3.
"""
from __future__ import annotations

import html
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
OUT_POSTS = ROOT / "p"

SITE_TITLE = "Журнал наблюдений"
SITE_SUBTITLE = "Заметки о железе, коде и цифрах, которые врут"
SITE_URL = "https://herasim228.github.io/notes"
AUTHOR = "Герасим"


# ---------- front matter ----------

def parse_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    raw = text[3:end].strip("\n")
    body = text[end + 4:].lstrip("\n")
    meta: dict = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            meta[key] = [v.strip() for v in val[1:-1].split(",") if v.strip()]
        else:
            meta[key] = val.strip('"').strip("'")
    return meta, body


# ---------- markdown (подмножество) ----------

def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    stash: list[str] = []

    def keep(snippet: str) -> str:
        stash.append(snippet)
        return f"\x00{len(stash) - 1}\x00"

    text = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{m.group(1)}</code>"), text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: keep(f'<a href="{html.escape(m.group(2), quote=True)}">{m.group(1)}</a>'),
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], text)
    return text


def md_to_html(src: str, up: str = "") -> str:
    out: list[str] = []
    lines = src.split("\n")
    i = 0
    para: list[str] = []

    def flush_para() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(para).strip())}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            flush_para()
            lang = stripped[3:].strip()
            i += 1
            buf: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            cls = f' class="lang-{html.escape(lang, quote=True)}"' if lang else ""
            code = html.escape("\n".join(buf), quote=False)
            out.append(f"<pre><code{cls}>{code}</code></pre>")
            continue

        if not stripped:
            flush_para()
            i += 1
            continue

        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            flush_para()
            level = len(m.group(1))
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue

        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            flush_para()
            out.append("<hr>")
            i += 1
            continue

        m = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", stripped)
        if m:
            flush_para()
            alt, src_path = m.group(1), m.group(2)
            url = src_path if src_path.startswith(("http://", "https://")) else up + src_path
            cap = f"<figcaption>{inline(alt)}</figcaption>" if alt else ""
            out.append(
                f'<figure><img src="{html.escape(url, quote=True)}" '
                f'alt="{html.escape(alt, quote=True)}">{cap}</figure>'
            )
            i += 1
            continue

        if stripped.startswith(">"):
            flush_para()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote><p>{inline(' '.join(buf))}</p></blockquote>")
            continue

        if re.match(r"^[-*]\s+", stripped):
            flush_para()
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            body = "".join(f"<li>{inline(it)}</li>" for it in items)
            out.append(f"<ul>{body}</ul>")
            continue

        if re.match(r"^\d+\.\s+", stripped):
            flush_para()
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            body = "".join(f"<li>{inline(it)}</li>" for it in items)
            out.append(f"<ol>{body}</ol>")
            continue

        para.append(stripped)
        i += 1

    flush_para()
    return "\n".join(out)


# ---------- шаблоны ----------

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="stylesheet" href="{css}">
<link rel="alternate" type="application/rss+xml" title="{site}" href="{feed}">
</head>
<body>
<header class="site">
  <a class="brand" href="{home}">{site}</a>
  <p class="tagline">{subtitle}</p>
</header>
<main>
{content}
</main>
<footer class="site">
  <p>{author} · <a href="{feed}">RSS</a> · <a href="{about}">о журнале</a></p>
</footer>
</body>
</html>
"""

POST_TMPL = """
<article>
  <p class="meta"><time datetime="{iso}">{human}</time>{tags}</p>
  <h1>{title}</h1>
  {body}
</article>
<nav class="pager">
  <a href="../index.html">← все заметки</a>
</nav>
"""

INDEX_TMPL = """
<section class="intro">
  <p>Короткие разборы: что проверил, чем измерил, где метрика соврала.
  Без прогнозов и без «десяти трендов».</p>
</section>
<ul class="postlist">
{items}
</ul>
"""


def human_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    months = ["января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря"]
    return f"{d.day} {months[d.month - 1]} {d.year}"


def page(title: str, description: str, content: str, depth: int = 0) -> str:
    up = "../" * depth
    return PAGE.format(
        title=html.escape(title),
        description=html.escape(description, quote=True),
        css=up + "style.css",
        feed=up + "feed.xml",
        home=up + "index.html",
        about=up + "p/about.html",
        site=html.escape(SITE_TITLE),
        subtitle=html.escape(SITE_SUBTITLE),
        author=html.escape(AUTHOR),
        content=content.strip(),
    )


def build() -> int:
    if not CONTENT.is_dir():
        print("нет каталога content/", file=sys.stderr)
        return 1

    posts = []
    for path in sorted(CONTENT.glob("*.md")):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        if not meta.get("title") or not meta.get("date"):
            print(f"пропуск {path.name}: нет title или date", file=sys.stderr)
            continue
        slug = meta.get("slug") or path.stem
        posts.append({
            "slug": slug,
            "title": meta["title"],
            "date": meta["date"],
            "iso": meta["date"],
            "human": human_date(meta["date"]),
            "summary": meta.get("summary", ""),
            "tags": meta.get("tags", []),
            "draft": str(meta.get("draft", "")).lower() in {"true", "yes", "1"},
            "html": md_to_html(body, up="../"),
            "source": path,
        })

    published = sorted((p for p in posts if not p["draft"]),
                       key=lambda p: p["date"], reverse=True)

    OUT_POSTS.mkdir(exist_ok=True)
    for p in posts:
        if p["draft"] and p["slug"] != "about":
            continue
        tags = ""
        if p["tags"]:
            tags = " · " + " ".join(f'<span class="tag">{html.escape(t)}</span>' for t in p["tags"])
        body = POST_TMPL.format(iso=p["iso"], human=p["human"], tags=tags,
                                title=html.escape(p["title"]), body=p["html"])
        (OUT_POSTS / f"{p['slug']}.html").write_text(
            page(p["title"], p["summary"] or p["title"], body, depth=1), encoding="utf-8")

    items = []
    for p in published:
        items.append(
            '  <li><a href="p/{slug}.html"><span class="date">{human}</span>'
            '<span class="headline">{title}</span></a>'
            '<p class="summary">{summary}</p></li>'.format(
                slug=p["slug"], human=p["human"], title=html.escape(p["title"]),
                summary=inline(p["summary"]))
        )
    (ROOT / "index.html").write_text(
        page(SITE_TITLE, SITE_SUBTITLE, INDEX_TMPL.format(items="\n".join(items))),
        encoding="utf-8")

    feed_items = []
    for p in published[:20]:
        feed_items.append(f"""  <item>
    <title>{html.escape(p['title'])}</title>
    <link>{SITE_URL}/p/{p['slug']}.html</link>
    <guid isPermaLink="true">{SITE_URL}/p/{p['slug']}.html</guid>
    <pubDate>{p['iso']}T09:00:00+00:00</pubDate>
    <description>{html.escape(p['summary'])}</description>
  </item>""")
    (ROOT / "feed.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0">
<channel>
  <title>{html.escape(SITE_TITLE)}</title>
  <link>{SITE_URL}</link>
  <description>{html.escape(SITE_SUBTITLE)}</description>
  <language>ru</language>
{chr(10).join(feed_items)}
</channel>
</rss>
""", encoding="utf-8")

    # стили и статика рядом с html
    for name in ("style.css",):
        src = ROOT / "assets" / name
        if src.exists():
            shutil.copyfile(src, ROOT / name)

    (ROOT / ".nojekyll").touch()
    print(f"собрано: {len(published)} заметок")
    for p in published:
        print(f"  p/{p['slug']}.html — {p['title']} ({p['date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
