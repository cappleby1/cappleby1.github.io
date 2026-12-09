#!/usr/bin/env python3
"""Build the Catlog from _catlog/posts/*.md.

    python3 _catlog/build.py              build into catlog/, feed, sitemap, llms.txt and the home page's Catlog card
    python3 _catlog/build.py --check      exit 1 if the built files are out of date
    python3 _catlog/build.py --preview D  copy the site to D and build there, drafts included

catlog/ belongs to this script: it is wiped and rewritten on every build, so never edit it by hand.
Needs the pinned packages in _catlog/requirements.txt. See _catlog/README.md for writing posts.
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import filecmp
import html
import json
import math
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import markdown
from pygments.lexers import get_lexer_by_name
from pygments.token import Comment, Keyword, Name, Number, Operator, String
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "_catlog"
SITE = "https://cappleby.online"
DEFAULT_IMAGE = "/Images/little-line.jpg"

FLAG = '<path d="M7 21V4"/><path d="M7 5h11l-3 4 3 4H7"/>'
TRAIN = '<rect x="5" y="3" width="14" height="14" rx="3"/><path d="M5 11h14M8 21l2-4M16 21l-2-4"/><circle cx="9" cy="14" r=".6"/><circle cx="15" cy="14" r=".6"/>'

NEWSPAPER = ('<svg class="post-art-paper" viewBox="0 0 560 320" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect class="np-bg" width="560" height="320"/><g class="np-stars"><circle cx="48" cy="40" r="1.6"/><circle cx="120" cy="250" r="1.3"/><circle cx="500" cy="60" r="1.8"/><circle cx="460" cy="270" r="1.4"/><circle cx="80" cy="150" r="1.2"/><circle cx="520" cy="170" r="1.3"/></g><g transform="rotate(7 300 170)"><rect class="np-under" x="190" y="46" width="230" height="250" rx="8"/></g><g transform="rotate(-4 280 165)"><rect class="np-shadow" x="170" y="42" width="230" height="256" rx="8"/><rect class="np-paper" x="164" y="34" width="230" height="256" rx="8"/><text class="np-mast" x="279" y="70" text-anchor="middle">THE CATLOG</text><path class="np-rule" d="M182 80 H376 M182 85 H376"/><rect class="np-headline" x="182" y="96" width="194" height="12" rx="3"/><rect class="np-headline" x="182" y="114" width="130" height="12" rx="3"/><rect class="np-photo" x="182" y="138" width="90" height="70" rx="4"/><circle class="np-sun" cx="254" cy="154" r="7"/><path class="np-hill" d="M182 208 V188 L204 168 L222 186 L238 174 L272 200 V208z"/><path class="np-text" d="M284 142 H376 M284 154 H376 M284 166 H366 M284 178 H376 M284 190 H350 M284 202 H376 M182 222 H376 M182 234 H376 M182 246 H360 M182 258 H376 M182 270 H320"/></g></svg>')  # the card art for a post with no picture

# Project tags, in the order the filters show. "try" adds a card after the post linking to a public app.
TAGS = {
    "little-line": {"name": "Little Line", "image": "/Images/little-line.jpg",
                    "try": ("Try Little Line", "A cosy focus timer where every session is a train trip.",
                            "/little-line/", "Open Little Line", TRAIN)},
    "waymark": {"name": "Waymark", "image": "/Images/waymark.jpg",
                "try": ("Try Waymark", "Free running plans from 5K to 50 miles. Nothing leaves your device.",
                        "/waymark/", "Open Waymark", FLAG)},
    "pulse": {"name": "Pulse"},
    "home-server": {"name": "Home server"},
    "watch": {"name": "Watch"},
    "mac": {"name": "Mac"},
    "games": {"name": "Games"},
    "site": {"name": "Cat’s Corner"},
}

FIELDS = {"title", "summary", "tag", "date", "time", "updated", "image", "image_alt", "slug", "draft", "allow"}

# Things that must never reach the public site. A post can skip a check with `allow: name, name`.
CHECKS = {
    "token": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|AKIA[0-9A-Z]{16}|\bsk-[A-Za-z0-9_-]{20,}|xox[abprs]-|-----BEGIN [A-Z ]*PRIVATE KEY"),
    "secret": re.compile(r"\b[A-Z][A-Z0-9_]*(?:PIN|TOKEN|SECRET|PASSWORD|API_KEY)\s*[=:]\s*['\"]?[^\s'\"<]{3,}"),
    "private-ip": re.compile(r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}\b"),
    "tailnet": re.compile(r"\.ts\.net\b|(?:https?://|ssh\s+)homeserver\b|\bhomeserver:\d"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b", re.I),
}

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}


class BuildError(Exception):
    pass


# ---------- posts ----------

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def long_date(d: dt.date) -> str:
    return f"{d.day} {d:%B %Y}"


def read_post(path: Path) -> dict:
    where = path.relative_to(ROOT)
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})-([a-z0-9-]+)\.md", path.name)
    if not m:
        raise BuildError(f"{where}: name it YYYY-MM-DD-some-slug.md (lower case, digits and hyphens)")
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    fm = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not fm:
        raise BuildError(f"{where}: start with a --- block holding title, summary and tag")
    meta = {}
    for n, line in enumerate(fm.group(1).splitlines(), 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or key not in FIELDS:
            raise BuildError(f"{where}:{n}: expected one of {', '.join(sorted(FIELDS))} then a colon")
        meta[key] = value.strip()
    for key in ("title", "summary", "tag"):
        if not meta.get(key):
            raise BuildError(f"{where}: missing {key}")
    if meta["tag"] not in TAGS:
        raise BuildError(f"{where}: tag must be one of {', '.join(TAGS)}")

    def date(key, default=None):
        raw = meta.get(key, default)
        if raw is None:
            return None
        try:
            return dt.date.fromisoformat(raw)
        except ValueError:
            raise BuildError(f"{where}: {key} must look like 2026-12-03") from None

    when = meta.get("time", "")  # optional HH:MM, so posts from the same day keep their order
    if when and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", when):
        raise BuildError(f"{where}: time must look like 20:45")

    slug = meta.get("slug", m.group(2))
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in {"img", "feed.xml"}:
        raise BuildError(f"{where}: slug must be lower case letters, digits and hyphens")
    post = {
        "path": path, "where": where, "slug": slug, "tag": meta["tag"],
        "title": meta["title"], "summary": meta["summary"],
        "date": date("date", m.group(1)), "time": when, "draft": meta.get("draft", "").lower() in {"true", "yes"},
        "image": meta.get("image", ""), "image_alt": meta.get("image_alt", ""),
        "allow": {a.strip() for a in meta.get("allow", "").split(",") if a.strip()},
        "source": text[fm.end():],
    }
    post["updated"] = date("updated")
    if post["updated"] and post["updated"] < post["date"]:
        raise BuildError(f"{where}: updated is before date")
    unknown = post["allow"] - CHECKS.keys()
    if unknown:
        raise BuildError(f"{where}: allow only knows {', '.join(CHECKS)}")
    for name, rx in CHECKS.items():
        if name in post["allow"]:
            continue
        hit = rx.search(text)
        if hit:
            line = text.count("\n", 0, hit.start()) + 1
            raise BuildError(f"{where}:{line}: looks like {name} ({hit.group(0)[:24]!r}). Take it out, "
                             f"or add `allow: {name}` if it is safe to publish")
    return post


# ---------- markdown ----------

def inline(text: str) -> str:
    """Markdown for one line (titles, summaries): smart quotes and `code`, no paragraph."""
    out = markdown.markdown(text, extensions=["smarty"])
    return re.sub(r"^<p>(.*)</p>$", r"\1", out, flags=re.S)


def plain(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def token_class(ttype) -> str:
    if ttype in Comment:
        return "c"
    if ttype in Keyword or ttype in Operator.Word:
        return "k"
    if ttype in String:
        return "s"
    if ttype in Number:
        return "n"
    if ttype in Name.Function or ttype in Name.Builtin or ttype in Name.Class or ttype in Name.Decorator:
        return "f"
    return ""


def highlight(m: re.Match) -> str:
    lang, code = m.group(1), html.unescape(m.group(2))
    try:
        lexer = get_lexer_by_name(lang, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return m.group(0)
    parts, cls, buf = [], None, []

    def flush():
        if buf:
            text = esc("".join(buf))
            parts.append(f'<span class="tok-{cls}">{text}</span>' if cls else text)

    for ttype, value in lexer.get_tokens(code):
        c = token_class(ttype)
        if c != cls:
            flush()
            cls, buf = c, []
        buf.append(value)
    flush()
    return f'<pre><code class="language-{esc(lang)}">{"".join(parts)}</code></pre>'


def render_body(post: dict, images: dict, preview: bool = False) -> str:
    md = markdown.Markdown(extensions=["fenced_code", "tables", "sane_lists", "smarty", "toc"],
                           extension_configs={"toc": {"permalink": False}})
    body = md.convert(post["source"])
    body = re.sub(r'<pre><code class="language-([\w+-]+)">(.*?)</code></pre>', highlight, body, flags=re.S)
    body = body.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")

    def image(m: re.Match) -> str:
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        src = attrs.get("src", "")
        if src.startswith("img/"):
            name = src[4:]
            if name not in images:
                raise BuildError(f"{post['where']}: no image _catlog/img/{name}")
            src = f"/catlog/img/{name}"
            size = images[name]["size"]
        elif src.startswith(("http://", "https://")):
            raise BuildError(f"{post['where']}: put images in _catlog/img, not on other sites ({src})")
        else:
            size = None
        tag = f'<img src="{src}" alt="{attrs.get("alt", "")}"'
        if size:
            tag += f' width="{size[0]}" height="{size[1]}"'
        tag += ' loading="lazy" decoding="async">'
        if not attrs.get("alt"):
            raise BuildError(f"{post['where']}: every image needs alt text: ![what it shows](img/...)")
        cap = attrs.get("title")
        return f"<figure>{tag}<figcaption>{cap}</figcaption></figure>" if cap else f"<figure>{tag}</figure>"

    body = re.sub(r"<p><img ([^>]*?)\s*/?></p>", image, body)

    # Notes for Claude, on a line of their own: [image: what to show] or [code: what to show]
    def note(m: re.Match) -> str:
        if not preview:
            raise BuildError(f"{post['where']}: still has a note to fill in: [{m.group(1)}: {plain(m.group(2))}]")
        return f'<p class="placeholder"><b>{m.group(1).capitalize()} to add:</b> {m.group(2)}</p>'

    body = re.sub(r"<p>\[(image|code):\s*(.*?)\]</p>", note, body, flags=re.S)
    if re.search(r'<img (?![^>]*loading="lazy")', body):
        raise BuildError(f"{post['where']}: put each image on a line of its own")
    words = len(re.findall(r"\w+", plain(body)))
    post["minutes"] = max(1, math.ceil(words / 200))
    return body


# ---------- images ----------

def image_size(data: bytes, ext: str):
    try:
        if ext == ".png":
            return struct.unpack(">II", data[16:24])
        if ext == ".gif":
            return struct.unpack("<HH", data[6:10])
        if ext in (".jpg", ".jpeg"):
            i = 2
            while i < len(data):
                marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + length
        if ext == ".webp":
            kind = data[12:16]
            if kind == b"VP8X":
                return (int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1)
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    except (struct.error, IndexError):
        pass
    return None


def strip_metadata(data: bytes, ext: str, name: str) -> bytes:
    """Drop EXIF, XMP, IPTC and text chunks (camera, time and location) and keep the picture."""
    if ext in (".jpg", ".jpeg"):
        if data[:2] != b"\xff\xd8":
            raise BuildError(f"_catlog/img/{name} is not a JPEG")
        out, i = bytearray(data[:2]), 2
        while i < len(data):
            if data[i] != 0xFF:
                raise BuildError(f"_catlog/img/{name}: could not read this JPEG")
            marker = data[i + 1]
            if marker == 0xDA:  # start of scan: the rest is the picture
                out += data[i:]
                break
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker not in (0xE1, 0xED, 0xFE):  # APP1 Exif/XMP, APP13 IPTC, comments
                out += data[i:i + 2 + length]
            i += 2 + length
        return bytes(out)
    if ext == ".png":
        out, i = bytearray(data[:8]), 8
        while i < len(data):
            length = struct.unpack(">I", data[i:i + 4])[0]
            kind = data[i + 4:i + 8]
            if kind not in (b"eXIf", b"tEXt", b"iTXt", b"zTXt", b"tIME"):
                out += data[i:i + 12 + length]
            i += 12 + length
        return bytes(out)
    if ext == ".webp":
        chunks, i = [], 12
        while i < len(data):
            kind, length = data[i:i + 4], struct.unpack("<I", data[i + 4:i + 8])[0]
            size = 8 + length + (length & 1)
            if kind not in (b"EXIF", b"XMP "):
                chunk = bytearray(data[i:i + size])
                if kind == b"VP8X":
                    chunk[8] &= ~0x0C  # clear the EXIF and XMP flags
                chunks.append(bytes(chunk))
            i += size
        body = b"WEBP" + b"".join(chunks)
        return b"RIFF" + struct.pack("<I", len(body)) + body
    return data  # GIF and SVG carry no camera data


def load_images() -> dict:
    images = {}
    folder = SRC / "img"
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.name.startswith("."):
            continue
        ext = path.suffix.lower()
        if ext not in IMAGE_TYPES or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", path.name):
            raise BuildError(f"_catlog/img/{path.name}: use .jpg, .png, .gif, .webp or .svg, "
                             "named in lower case without spaces")
        data = strip_metadata(path.read_bytes(), ext, path.name)
        images[path.name] = {"data": data, "size": image_size(data, ext)}
    return images


# ---------- pages ----------

def fill(template: str, values: dict) -> str:
    def put(m):
        if m.group(1) not in values:
            raise BuildError(f"template slot {{{{{m.group(1)}}}}} has no value")
        return values[m.group(1)]
    return re.sub(r"{{(\w+)}}", put, template)


def json_ld(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")


def meta_line(post: dict, link_tag: bool = False) -> str:
    name = esc(TAGS[post["tag"]]["name"])
    chip = (f'<a class="chip" href="/catlog/#{post["tag"]}">{name}</a>' if link_tag
            else f'<span class="chip">{name}</span>')
    return (f'{chip}<time datetime="{post["date"].isoformat()}">{long_date(post["date"])}</time>'
            f'<span class="mins">{post["minutes"]} min read</span>')


def post_image(post: dict, fallback: str = DEFAULT_IMAGE, project: bool = True) -> tuple[str, str]:
    """The post's card picture, else the first picture in the post, else (with `project`) its project's,
    else `fallback` (pass "" for none)."""
    if post["image"]:
        return f"/catlog/{post['image']}", post["image_alt"]
    m = re.search(r"!\[([^\]]*)\]\((img/[a-z0-9][a-z0-9._-]*)", post["source"])
    if m:
        return f"/catlog/{m.group(2)}", m.group(1)
    return (TAGS[post["tag"]].get("image", fallback) if project else fallback), ""


def common(year: int) -> dict:
    return {"year": str(year), "catlog_current": ' aria-current="page"'}


def render_index(posts: list, template: str, year: int) -> str:
    present = [t for t in TAGS if any(p["tag"] == t for p in posts)]
    filters = ['          <button type="button" class="filter" data-filter="all" aria-pressed="true">All</button>']
    filters += [f'          <button type="button" class="filter" data-filter="{t}" aria-pressed="false">'
                f'{esc(TAGS[t]["name"])}</button>' for t in present]
    def card(p: dict) -> str:
        src, alt = post_image(p, fallback="", project=False)  # never a picture the post doesn't have
        art = (f'<img src="{src}" alt="{esc(alt)}" loading="lazy">' if src else
               NEWSPAPER)  # a post with no picture of its own gets a plain newspaper, not a borrowed picture
        return f'''    <a class="card featured" href="/catlog/{p["slug"]}/" data-tag="{p["tag"]}">
      <div class="post-art">{art}</div>
      <div class="featured-text">
        <p class="meta">{meta_line(p)}</p>
        <h2>{p["title_html"]}</h2>
        <p class="summary">{p["summary_html"]}</p>
        <span class="btn btn-main">Read it</span>
      </div>
    </a>'''

    # Every post gets the same card: its picture, the summary and a Read it button, newest first.
    first = posts[0]
    featured = "\n".join(card(p) for p in posts).replace(' loading="lazy"', "", 1)
    description = "Build notes from Catherine Appleby: how Little Line, Waymark and her other small, cosy apps work."
    ld = {
        "@context": "https://schema.org", "@type": "Blog", "@id": f"{SITE}/catlog/#blog",
        "name": "Catlog", "url": f"{SITE}/catlog/", "inLanguage": "en-GB",
        "description": description, "author": {"@id": f"{SITE}/#person"},
        "isPartOf": {"@id": f"{SITE}/#website"},
        "blogPost": [{"@type": "BlogPosting", "headline": p["title_text"], "url": f"{SITE}/catlog/{p['slug']}/",
                      "datePublished": p["date"].isoformat()} for p in posts],
    }
    og_src, og_alt = post_image(first)
    return fill(template, {
        **common(year), "page_title": "Catlog – Cat’s Corner", "description": esc(description),
        "url": f"{SITE}/catlog/", "og_title": "Catlog", "og_image": SITE + og_src,
        "og_image_alt": esc(og_alt or "Cat’s Corner"), "json_ld": json_ld(ld),
        "filters": "\n".join(filters), "featured": featured,
    })


def render_post(post: dict, older, newer, template: str, year: int) -> str:
    tag = TAGS[post["tag"]]
    url = f"{SITE}/catlog/{post['slug']}/"
    src, alt = post_image(post)
    changed = post["updated"] or post["date"]
    updated = ""
    if post["updated"]:
        updated = (f'\n          <span class="mins">Updated <time datetime="{post["updated"].isoformat()}">'
                   f'{long_date(post["updated"])}</time></span>')
    try_card = ""
    if "try" in tag:
        title, blurb, href, button, icon = tag["try"]
        try_card = f'''      <div class="card try-card">
        <span class="book-icon"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{icon}</svg></span>
        <div><b>{esc(title)}</b><span>{esc(blurb)}</span></div>
        <a class="btn btn-main" href="{href}">{esc(button)}</a>
      </div>
'''
    pager = []
    if older:
        pager.append(f'        <a class="older" href="/catlog/{older["slug"]}/">← Older<span>{older["title_html"]}</span></a>')
    if newer:
        pager.append(f'        <a class="newer" href="/catlog/{newer["slug"]}/">Newer →<span>{newer["title_html"]}</span></a>')
    ld = {
        "@context": "https://schema.org", "@type": "BlogPosting", "@id": f"{url}#post",
        "headline": post["title_text"], "description": post["summary_text"], "url": url,
        "mainEntityOfPage": url, "inLanguage": "en-GB", "image": SITE + src,
        "datePublished": post["date"].isoformat(), "dateModified": changed.isoformat(),
        "author": {"@id": f"{SITE}/#person"}, "publisher": {"@id": f"{SITE}/#person"},
        "isPartOf": {"@id": f"{SITE}/catlog/#blog"}, "about": tag["name"],
    }
    return fill(template, {
        **common(year), "page_title": f"{esc(post['title_text'])} – Catlog",
        "description": esc(post["summary_text"]), "url": url, "og_title": esc(post["title_text"]),
        "og_image": SITE + src, "og_image_alt": esc(alt or tag["name"]), "json_ld": json_ld(ld),
        "date_iso": post["date"].isoformat(), "updated_iso": changed.isoformat(),
        "title": post["title_html"], "summary": post["summary_html"], "tag": post["tag"],
        "tag_name": esc(tag["name"]), "date": long_date(post["date"]), "minutes": str(post["minutes"]),
        "updated": updated, "body": post["body"], "try": try_card, "pager": "\n".join(pager),
    })


def rfc822(d: dt.date) -> str:
    return email.utils.format_datetime(dt.datetime(d.year, d.month, d.day, 12, tzinfo=dt.timezone.utc))


def render_feed(posts: list) -> str:
    def absolute(s):
        return re.sub(r'(src|href)="/(?!/)', rf'\1="{SITE}/', s)

    items = []
    for p in posts:
        url = f"{SITE}/catlog/{p['slug']}/"
        content = absolute(p["body"]).replace("]]>", "]]]]><![CDATA[>")
        items.append(f"""    <item>
      <title>{esc(p["title_text"])}</title>
      <link>{url}</link>
      <guid isPermaLink="true">{url}</guid>
      <pubDate>{rfc822(p["date"])}</pubDate>
      <category>{esc(TAGS[p["tag"]]["name"])}</category>
      <description>{esc(p["summary_text"])}</description>
      <content:encoded><![CDATA[{content}]]></content:encoded>
    </item>""")
    newest = max((p["updated"] or p["date"]) for p in posts)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Catlog</title>
    <link>{SITE}/catlog/</link>
    <atom:link href="{SITE}/catlog/feed.xml" rel="self" type="application/rss+xml"/>
    <description>Build notes from Catherine Appleby: how Little Line, Waymark and her other small, cosy apps work.</description>
    <language>en-gb</language>
    <lastBuildDate>{rfc822(newest)}</lastBuildDate>
{chr(10).join(items)}
  </channel>
</rss>
"""


# ---------- sitemap, llms.txt and the home page (only the Catlog's own marked block is touched) ----------

def replace_block(text: str, start: str, end: str, block: str, before: str, where: str) -> str:
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.S)
    if text.count(start) > 1 or text.count(end) > 1:
        raise BuildError(f"{where}: the Catlog markers appear more than once; tidy it by hand")
    if pattern.search(text):
        return pattern.sub(lambda m: block, text)
    if not block:
        return text
    i = text.find(before)
    if i < 0:
        return text.rstrip("\n") + "\n\n" + block
    return text[:i] + block + text[i:]


def update_sitemap(text: str, posts: list) -> str:
    block = ""
    if posts:
        rows = [("catlog/", max((p["updated"] or p["date"]) for p in posts))]
        rows += [(f"catlog/{p['slug']}/", p["updated"] or p["date"]) for p in posts]
        urls = "".join(f"  <url>\n    <loc>{SITE}/{loc}</loc>\n    <lastmod>{d.isoformat()}</lastmod>\n  </url>\n"
                       for loc, d in rows)
        block = f"  <!-- catlog:start (written by _catlog/build.py) -->\n{urls}  <!-- catlog:end -->\n"
    return replace_block(text, "  <!-- catlog:start", "<!-- catlog:end -->", block, "</urlset>", "sitemap.xml")


def update_llms(text: str, posts: list) -> str:
    block = ""
    if posts:
        lines = "".join(f"- [{p['title_text']}]({SITE}/catlog/{p['slug']}/): {p['summary_text']} "
                        f"({TAGS[p['tag']]['name']}, {long_date(p['date'])})\n" for p in posts)
        block = (f"<!-- catlog:start (written by _catlog/build.py) -->\n## Catlog\n\n"
                 f"Build notes about the projects, newest first. RSS: {SITE}/catlog/feed.xml\n\n"
                 f"{lines}<!-- catlog:end -->\n\n")
    return replace_block(text, "<!-- catlog:start", "<!-- catlog:end -->\n\n", block, "## Skills", "llms.txt")


def update_home(text: str, posts: list) -> str:
    """The latest post's title on the home page's Catlog card."""
    start, end = "          <!-- catlog-latest:start", "<!-- catlog-latest:end -->"
    latest = (f'          <p class="cl-latest"><span class="cl-latest-label">Latest</span> {posts[0]["title_html"]}</p>\n'
              if posts else "")
    block = f"{start} (written by _catlog/build.py) -->\n{latest}          {end}\n"
    return replace_block(text, start, end, block, '          <span class="btn btn-main door-go">Read the Catlog', "index.html")


# ---------- build ----------

def build(root: Path, drafts: bool) -> int:
    src_posts = SRC / "posts"
    posts = [read_post(p) for p in sorted(src_posts.glob("*.md"))] if src_posts.is_dir() else []
    seen = {}
    for p in posts:
        if p["slug"] in seen:
            raise BuildError(f"{p['where']} and {seen[p['slug']]} have the same slug")
        seen[p["slug"]] = p["where"]
    posts = [p for p in posts if drafts or not p["draft"]]
    posts.sort(key=lambda p: (p["date"], p["time"], p["slug"]), reverse=True)
    images = load_images()

    for p in posts:
        p["title_html"], p["summary_html"] = inline(p["title"]), inline(p["summary"])
        p["title_text"], p["summary_text"] = plain(p["title_html"]), plain(p["summary_html"])
        if p["image"]:
            if not p["image"].startswith("img/") or p["image"][4:] not in images:
                raise BuildError(f"{p['where']}: image should be img/<a file in _catlog/img>")
            if not p["image_alt"]:
                raise BuildError(f"{p['where']}: add image_alt to say what the image shows")
        p["body"] = render_body(p, images, preview=drafts)

    out = root / "catlog"
    if out.exists():
        shutil.rmtree(out)
    if posts:
        year = dt.date.today().year
        index_t = (SRC / "templates" / "index.html").read_text(encoding="utf-8")
        post_t = (SRC / "templates" / "post.html").read_text(encoding="utf-8")
        out.mkdir()
        (out / "index.html").write_text(render_index(posts, index_t, year), encoding="utf-8")
        for i, p in enumerate(posts):
            older = posts[i + 1] if i + 1 < len(posts) else None
            newer = posts[i - 1] if i > 0 else None
            (out / p["slug"]).mkdir()
            (out / p["slug"] / "index.html").write_text(render_post(p, older, newer, post_t, year), encoding="utf-8")
        (out / "feed.xml").write_text(render_feed(posts), encoding="utf-8")
        used = {n for n in images if any(f"/catlog/img/{n}" in p["body"] or p["image"] == f"img/{n}" for p in posts)}
        if used:
            (out / "img").mkdir()
            for n in sorted(used):
                (out / "img" / n).write_bytes(images[n]["data"])

    for name, update in (("sitemap.xml", update_sitemap), ("llms.txt", update_llms), ("index.html", update_home)):
        f = root / name
        if name == "index.html" and not f.is_file():
            continue  # a test copy of the site may have no home page
        f.write_text(update(f.read_text(encoding="utf-8"), posts), encoding="utf-8")
    return len(posts)


def copy_site(dest: Path):
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "_catlog", ".DS_Store"), dirs_exist_ok=True)


def differs(a: Path, b: Path) -> list:
    cmp = filecmp.dircmp(a, b, ignore=[".git", "_catlog", ".DS_Store"])
    out = [str(Path(cmp.left).relative_to(a) / n) for n in cmp.left_only + cmp.right_only]
    _, mismatch, errors = filecmp.cmpfiles(a, b, cmp.common_files, shallow=False)
    out += [str(Path(cmp.left).relative_to(a) / n) for n in mismatch + errors]
    for sub in cmp.common_dirs:
        out += [str(Path(sub) / x) for x in differs(a / sub, b / sub)]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="fail if catlog/, sitemap.xml, llms.txt or index.html are out of date")
    ap.add_argument("--preview", metavar="DIR", help="build a copy of the site in DIR, drafts included")
    args = ap.parse_args()
    try:
        if args.preview:
            dest = Path(args.preview).resolve()
            if dest == ROOT or ROOT in dest.parents:
                raise BuildError("--preview needs a folder outside the site repo")
            copy_site(dest)
            n = build(dest, drafts=True)
            print(f"Preview of {n} post(s) in {dest}. Serve it with: python3 -m http.server -d {dest}")
        elif args.check:
            with tempfile.TemporaryDirectory() as tmp:
                copy_site(Path(tmp))
                build(Path(tmp), drafts=False)
                stale = [d for d in differs(ROOT, Path(tmp)) if d.startswith("catlog") or d in ("sitemap.xml", "llms.txt", "index.html")]
            if stale:
                print("Out of date, run python3 _catlog/build.py:\n  " + "\n  ".join(sorted(stale)))
                return 1
            print("Catlog is up to date.")
        else:
            n = build(ROOT, drafts=False)
            print(f"Built {n} post(s)." if n else "No published posts yet: catlog/ is not built.")
    except BuildError as e:
        print(f"Catlog build stopped: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
