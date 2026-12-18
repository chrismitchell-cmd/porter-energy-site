#!/usr/bin/env python3
"""Build an importable Elementor template for one blog post.

    python3 elementor/scripts/build_post.py elementor/content/posts/<slug>.html

The content file is plain article HTML (h2/h3/p/ul/ol). The first line may be an
HTML comment with the post's SEO fields as JSON. Output:
    elementor/dist/posts/pes-post-<slug>.json   Templates > Saved Templates > Import

The template holds only the article body. The post title (H1), featured image,
category, date and sidebar come from the PES Single Post theme template.
A hidden HTML widget carries the article styles, so the post looks right even
on a page where the blog CSS is not installed.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import (CSS_FILE, DIST, Ids, button, column, section, template,  # noqa: E402
                   widget, px, box)

ARTICLE_TEXT = "#e9e9ea"


def article_css():
    """Every .pes-article rule from the site CSS, plus the placeholder highlight."""
    css = CSS_FILE.read_text()
    rules = re.findall(r"^\.elementor \.pes-article[^{]*\{[^}]*\}", css, re.M)
    root = re.search(r":root\s*\{[^}]*\}", css)
    vars_ = re.sub(r"\s+", " ", root.group(0)) + "\n" if root else ""
    extra = [
        ".elementor .pes-article mark{padding:2px 6px;color:#111;background:var(--pes-gold);font-weight:600}",
        ".elementor .pes-article h2:first-child{margin-top:0}",
        ".elementor .pes-post-html{display:none}",
        "@media (max-width:767px){.elementor .pes-article{font-size:17px}.elementor .pes-article h2{font-size:27px}}",
    ]
    return "<style>" + vars_ + "\n".join(rules + extra) + "</style>"


def article_widget(ids, html):
    # Explicit colour/font so Elementor's Global Colours/Fonts can't be stamped over them.
    return widget(ids, "text-editor", "pes-article", editor=html, text_color=ARTICLE_TEXT,
                  typography_typography="custom", typography_font_family="Inter",
                  __globals__={"text_color": "", "typography_typography": ""})


def main(src):
    src = Path(src)
    raw = src.read_text()
    meta = {}
    m = re.match(r"\s*<!--(.*?)-->", raw, re.S)
    if m:
        meta = json.loads(m.group(1))
        raw = raw[m.end():]
    slug = src.stem
    ids = Ids(f"post-{slug}")
    # one Text Editor per H2 section, so each part is easy to find and edit
    parts = [p.strip() for p in re.split(r"(?=<h2[ >])", raw.strip()) if p.strip()]
    widgets = [widget(ids, "html", "pes-post-html", html=article_css())]
    widgets += [article_widget(ids, p) for p in parts]
    widgets.append(button(ids, {"text": "Book An Appointment", "url": "/contact-us/#book-appointment"},
                          "pes-btn-solid"))
    content = [section(ids, [column(ids, 100, widgets, padding=box(0, 0, 0, 0))],
                       "pes-post-content", title="Post article", layout="full_width",
                       gap="no", padding=box(0, 0, 0, 0))]
    title = "PES Post – " + meta.get("h1", slug)
    out = DIST / "posts" / f"pes-post-{slug}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = template(title, "page", content, {"hide_title": ""})
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(out.relative_to(DIST.parent), f"{len(parts)} text blocks")


if __name__ == "__main__":
    for a in sys.argv[1:]:
        main(a)
