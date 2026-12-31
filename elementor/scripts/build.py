#!/usr/bin/env python3
"""Build Elementor templates for Porter Energy Systems pages.

    python3 elementor/scripts/build.py                     # every file in elementor/content/
    python3 elementor/scripts/build.py elementor/content/home.json

For each content file this writes:
    elementor/dist/<slug>.json          full page  -> Templates > Saved Templates > Import
    elementor/dist/preview/<slug>.html  rough browser preview (no WordPress needed)
and, once, one file per reusable block:
    elementor/dist/blocks/pes-*.json    single sections to insert into any page

Templates use classic Sections/Columns (not Flexbox Containers) so they import
on every Elementor version, with or without the Container feature switched on.
The page template carries its own styles in a hidden "PES Styles" section, so
nothing has to be pasted into the Customizer for it to look right.
"""
import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
CSS_FILE = ROOT / "css" / "pes-global.css"
TEMPLATE_VERSION = "0.4"


# ---------------------------------------------------------------------------
# Elementor element helpers
# ---------------------------------------------------------------------------
class Ids:
    """Deterministic 7-char hex ids so rebuilding gives a stable diff."""

    def __init__(self, seed):
        self.seed, self.n = seed, 0

    def __call__(self):
        self.n += 1
        return hashlib.sha1(f"{self.seed}:{self.n}".encode()).hexdigest()[:7]


def px(size, unit="px"):
    return {"unit": unit, "size": size, "sizes": []}


def box(top, right, bottom, left, unit="px"):
    return {"unit": unit, "top": str(top), "right": str(right), "bottom": str(bottom),
            "left": str(left), "isLinked": False}


def section(ids, columns, classes="", title="", inner=False, **settings):
    s = {"layout": "boxed", "gap": "default", "content_width": px(1140)}
    if classes:
        s["css_classes"] = classes
    if title:
        s["_title"] = title  # name shown in Elementor's Navigator
    s.update(settings)
    for c in columns:
        c["isInner"] = inner
    return {"id": ids(), "elType": "section", "isInner": inner, "settings": s, "elements": columns}


def column(ids, size, widgets, classes="", **settings):
    s = {"_column_size": 100 if size == 100 else 50, "_inline_size": size}
    if classes:
        s["css_classes"] = classes
    s.update(settings)
    return {"id": ids(), "elType": "column", "isInner": False, "settings": s, "elements": widgets}


def widget(ids, kind, classes="", **settings):
    if classes:
        settings["_css_classes"] = classes
    return {"id": ids(), "elType": "widget", "widgetType": kind, "isInner": False,
            "settings": settings, "elements": []}


def heading(ids, text, tag, classes):
    return widget(ids, "heading", classes, title=text, header_size=tag)


def text(ids, body, classes="pes-body"):
    return widget(ids, "text-editor", classes, editor=f"<p>{body}</p>")


def button(ids, btn, classes="pes-btn"):
    classes = btn.get("style", classes)
    # set Elementor's own alignment too, so centring does not depend on the site CSS
    align = {"align": a} if (a := next((x for x in ("center",) if f"pes-align-{x}" in classes), None)) else {}
    return widget(ids, "button", classes, text=btn["text"], **align,
                  link={"url": btn["url"], "is_external": "", "nofollow": "", "custom_attributes": ""})


def image(ids, url, classes, alt="", preview=None):
    # No url -> leave the setting out so Elementor shows its own placeholder.
    extra = {"image": {"url": url, "id": "", "alt": alt, "source": "library"}} if url else {}
    w = widget(ids, "image", classes, image_size="full", **extra)
    PREVIEW_SRC[w["id"]] = preview
    return w


FA_ICONS = json.loads((ROOT / "scripts" / "preview-fa" / "icons.json").read_text())  # Font Awesome 5 Free (CC BY 4.0)


def fa_svg(fa_class, cls="pes-ico"):
    """A Font Awesome icon as inline SVG – no icon font needed (HTML widgets and the preview)."""
    key = " ".join(fa_class.split()[:2])
    if key not in FA_ICONS:
        raise KeyError(f"unknown Font Awesome icon: {fa_class}")
    vb, d = FA_ICONS[key]
    paths = "".join(f'<path d="{x}"/>' for x in (d if isinstance(d, list) else [d]))
    return f'<svg class="{cls}" viewBox="{vb}" width="1em" height="1em" fill="currentColor" aria-hidden="true">{paths}</svg>'


def two_tone(title, accent=""):
    """White heading text with an optional gold-gradient part ("SAY IT IN YOUR OWN WAY")."""
    return f'{title} <span class="pes-accent">{accent}</span>' if accent else title


def video(ids, url, classes, preview=None, poster=None):
    # No url -> Elementor's sample video shows until the real YouTube/Vimeo link is pasted in.
    # An .mp4 link plays from the Media Library ("Self hosted"); poster = cover image.
    if url and url.lower().endswith((".mp4", ".webm", ".mov")):
        extra = {"hosted_url": {"url": url, "id": "", "source": "library"}}
        kind = "hosted"
    else:
        extra = {"youtube_url": url} if url else {}
        kind = "youtube"
    if poster:
        extra.update(show_image_overlay="yes", image_overlay={"url": poster, "id": "", "source": "library"})
    w = widget(ids, "video", classes, video_type=kind, **extra)
    PREVIEW_SRC[w["id"]] = poster or preview
    return w


def icon_list(ids, items, classes, fa_class="fas fa-check"):
    return widget(ids, "icon-list", classes, icon_list=[
        {"_id": ids(), "text": t, "selected_icon": fa(fa_class)} for t in items])


def accordion(ids, items, classes):
    return widget(ids, "accordion", classes,
                  tabs=[{"_id": ids(), "tab_title": q["q"], "tab_content": f"<p>{q['a']}</p>"} for q in items],
                  selected_icon=fa("fas fa-plus"), selected_active_icon=fa("fas fa-minus"),
                  icon_align="right", title_html_tag="h3", faq_schema="yes")


def bg_image(url, overlay="rgba(16,16,17,0.82)"):
    """Section background photo with a dark overlay (empty url -> just the overlay colour)."""
    s = {"background_overlay_background": "classic", "background_overlay_color": overlay}
    if url:
        s.update({"background_background": "classic",
                  "background_image": {"url": url, "id": "", "source": "library"},
                  "background_position": "center center", "background_size": "cover"})
    return s


def frame_classes(b, default="orange"):
    """CSS classes for a framed image/video: orange-gradient line, or navy with "frame": "blue"."""
    return "pes-frame" + (" pes-frame-blue" if b.get("frame", default) == "blue" else "")


def fa(fa_class):
    library = "fa-regular" if fa_class.startswith("far ") else "fa-solid"
    return {"value": fa_class, "library": library}


def icon_box(ids, fa_class, classes, title="", description="", position="top", title_tag="h3", link=""):
    extra = {"link": {"url": link, "is_external": "", "nofollow": "", "custom_attributes": ""}} if link else {}
    return widget(ids, "icon-box", classes, **extra, selected_icon=fa(fa_class), view="default",
                  position=position, title_text=title, description_text=description,
                  title_size=title_tag, content_vertical_alignment="middle")


# ---------------------------------------------------------------------------
# Blocks – one function per section type in the design
# ---------------------------------------------------------------------------
def block_styles(ids, _b=None):
    css = CSS_FILE.read_text()
    return section(
        ids,
        [column(ids, 100, [widget(ids, "html", "pes-styles-widget", html=f"<style>\n{css}</style>")])],
        "pes-styles",
        title="PES Styles – keep this section (hidden on the live site)",
        layout="full_width",
        gap="no",
    )


def block_hero(ids, b):
    centered = b.get("align") == "center"
    bg = {}
    if b.get("image"):
        bg = {"background_background": "classic",
              "background_image": {"url": b["image"], "id": "", "source": "library"},
              "background_position": "center center", "background_size": "cover"}
    if b.get("video"):  # MP4 or YouTube link; the image (if any) is the fallback on phones
        bg.update({"background_background": "video", "background_video_link": b["video"],
                   "background_play_on_mobile": "yes"})
        if b.get("image"):
            bg["background_video_fallback"] = {"url": b["image"], "id": "", "source": "library"}
    if centered:
        overlay = {"background_overlay_background": "classic",
                   "background_overlay_color": "rgba(12,12,14,0.62)"}
    else:
        overlay = {"background_overlay_background": "gradient",
                   "background_overlay_color": "rgba(0,0,0,0.78)",
                   "background_overlay_color_stop": px(0, "%"),
                   "background_overlay_color_b": "rgba(0,0,0,0.05)",
                   "background_overlay_color_b_stop": px(80, "%"),
                   "background_overlay_gradient_angle": px(90, "deg")}
    widgets = ([heading(ids, b["kicker"], "p", "pes-kicker")] if b.get("kicker") else []) + [
        heading(ids, two_tone(b["title"], b.get("accent")), "h1", "pes-h1"),
    ] + ([heading(ids, b["tagline"], "p", "pes-hero-tag")] if b.get("tagline") else []) + [
        text(ids, b["text"], "pes-lead"),
    ] + ([heading(ids, b["note"], "p", b.get("note_class", "pes-hero-note"))] if b.get("note") else [])
    btns = [button(ids, b["button"])] if b.get("button") else []
    if b.get("button2"):
        btns.append(button(ids, b["button2"], "pes-btn"))
    if len(btns) > 1:  # side by side
        for w in btns:
            w["settings"]["_css_classes"] += " pes-btn-inline"
            w["settings"]["_element_width"] = "auto"
    widgets += btns
    tall = b.get("height", 680 if centered else 640)
    return section(
        ids,
        [column(ids, 100, widgets)],
        "pes-section pes-hero" + (" pes-hero-center" if centered else ""),
        title="Hero",
        height="min-height",
        custom_height=px(tall),
        custom_height_mobile=px(min(tall, 560 if centered else 520)),
        column_position="middle",
        padding=box(80, 0, 80, 0),
        **overlay,
        **bg,
    )


def block_feature(ids, b):
    reverse = b.get("layout") == "image-left"
    frame = frame_classes(b)
    copy = column(ids, 50, [
        heading(ids, b["title"], "h2", "pes-h2"),
        heading(ids, b["subtitle"], "p", "pes-subhead"),
        text(ids, b["text"]),
        button(ids, b["button"], "pes-btn pes-btn-more"),
    ], content_position="center")
    media = column(ids, 50, [image(ids, b.get("image"), frame, b["title"])], content_position="center")
    return section(
        ids,
        [media, copy] if reverse else [copy, media],
        "pes-section pes-feature" + (" pes-feature-reverse" if reverse else ""),
        title=f"Feature – {b['title']}",
        gap="wider",
        structure="20",
        column_position="middle",
        padding=box(110, 0, 110, 0),
        padding_mobile=box(70, 0, 70, 0),
    )


def block_process(ids, b):
    n = len(b["steps"])
    steps = [
        column(ids, round(100 / n, 3), [
            heading(ids, str(i), "h3", "pes-step-num"),
            icon_box(ids, s["icon"], "pes-step-card", title=s.get("title", ""), description=s["text"]),
        ], "pes-step")
        for i, s in enumerate(b["steps"], 1)
    ]
    cards = section(ids, steps, "pes-steps", inner=True, gap="extended", structure=f"{n}0")
    top = [heading(ids, b["title"], "h2", "pes-title-circuit")]
    if b.get("subtitle"):
        top.append(heading(ids, b["subtitle"], "p", "pes-eyebrow pes-center"))
    if b.get("lead"):
        top.append(text(ids, b["lead"], "pes-lead pes-center"))
    bottom = [button(ids, b["button"], "pes-btn-solid pes-align-center")] if b.get("button") else []
    return section(
        ids,
        [column(ids, 100, top + [cards] + bottom)],
        "pes-section pes-process",
        title=b.get("label", "Our Process"),
        padding=box(80, 0, 110, 0),
        **(bg_image(b["image"], b.get("overlay", "rgba(16,16,17,0.82)")) if b.get("image") else {}),
    )


def block_intro(ids, b):
    """'What is …' – kicker, two-tone heading, text, two misconceptions | video + button."""
    points = section(ids, [
        column(ids, 50, [heading(ids, p["title"], "h3", "pes-h4 pes-accent-title"), text(ids, p["text"])])
        for p in b.get("points", [])
    ], "pes-points", inner=True, gap="default", structure="20") if b.get("points") else None
    copy = column(ids, 55, [
        heading(ids, b["kicker"], "p", "pes-eyebrow"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        text(ids, b["text"]),
    ] + ([heading(ids, b["points_title"], "h3", "pes-h4 pes-center")] if b.get("points_title") else [])
      + ([points] if points else []), content_position="center")
    frame = frame_classes(b, "blue")
    shot = (image(ids, b.get("image"), frame, b["title"], "img/video.jpg") if b.get("media") == "image"
            else video(ids, b.get("video"), frame, "img/video.jpg"))
    media = column(ids, 45, [shot]
                   + ([button(ids, b["button"], "pes-btn pes-align-center")] if b.get("button") else []),
                   content_position="center")
    return section(ids, [copy, media], "pes-section pes-feature", title="Intro – What is it",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0))


def block_band(ids, b):
    """'Why it matters' – centred statement over a darkened photo, gradient lines top and bottom."""
    return section(ids, [column(ids, 100, (
        [heading(ids, b["kicker"], "p", "pes-eyebrow pes-center")] if b.get("kicker") else []) + [
        heading(ids, two_tone(b["title"], b.get("accent")), b.get("tag", "h2"), "pes-h2 pes-h2-mixed pes-center"),
        text(ids, b["text"], "pes-lead pes-center"),
    ] + ([button(ids, b["button"], "pes-btn-solid pes-align-center")] if b.get("button") else []))],
        "pes-section pes-band" + (" " + b["classes"] if b.get("classes") else ""), title=b.get("label", "Problem band – Why it matters"),
        column_position="middle", padding=box(110, 0, 110, 0), padding_mobile=box(80, 0, 80, 0),
        **bg_image(b.get("image"), b.get("overlay", "rgba(16,16,17,0.82)")))


def block_benefits(ids, b):
    """Key benefits – framed photo | kicker, two-tone heading, text, checklist, CTA."""
    frame = frame_classes(b)
    media = column(ids, 47, [image(ids, b.get("image"), frame, b["title"], "img/sunset.jpg")],
                   content_position="center")
    copy = column(ids, 53, [
        heading(ids, b["kicker"], "p", "pes-eyebrow"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        text(ids, b["text"]),
        heading(ids, b["list_title"], "h3", "pes-subhead"),
        icon_list(ids, b["items"], "pes-checklist"),
        button(ids, b["button"], "pes-btn-solid"),
    ], content_position="center")
    return section(ids, [media, copy], "pes-section pes-feature pes-feature-reverse", title="Key benefits",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0))


def block_media(ids, b):
    """Punch line – two-tone heading + paragraph | framed video."""
    copy = column(ids, 48, ([heading(ids, b["kicker"], "p", "pes-eyebrow")] if b.get("kicker") else []) + [
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        text(ids, b["text"]),
    ] + ([button(ids, b["button"], b["button"].get("style", "pes-btn pes-btn-more"))] if b.get("button") else []),
        content_position="center")
    media = column(ids, 52, [video(ids, b.get("video"), frame_classes(b), "img/video.jpg", b.get("poster"))],
                   content_position="center")
    return section(ids, [copy, media], "pes-section pes-feature", title=b.get("label", "Punch line + video"),
                   gap="wider", structure="20", column_position="middle",
                   padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0))


def block_audience(ids, b):
    """Who it's for – photo cards; the description slides in on hover (always shown on phones)."""
    n = len(b["cards"])
    cards = []
    for c in b["cards"]:
        col = column(ids, round(100 / n, 3), [
            heading(ids, c["title"], "h3", "pes-card-title"),
            text(ids, c["text"], "pes-card-text"),
        ], "pes-audience-card", **({"background_background": "classic",
                                    "background_image": {"url": c["image"], "id": "", "source": "library"},
                                    "background_position": "center center", "background_size": "cover"}
                                   if c.get("image") else {}))
        PREVIEW_SRC[col["id"]] = "img/rack.jpg"
        cards.append(col)
    per = b.get("per_row", n)
    if per < n:
        for c in cards:
            c["settings"]["_inline_size"] = round(100 / per, 3)
    rows = [section(ids, cards[i:i + per], "pes-audience", inner=True, gap="narrow", structure=f"{min(per, n - i)}0")
            for i in range(0, n, per)]
    return section(ids, [column(ids, 100, (
        [heading(ids, b["kicker"], "p", "pes-eyebrow pes-center")] if b.get("kicker") else []) + [
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center"),
    ] + ([text(ids, b["text"], "pes-lead pes-center")] if b.get("text") else []) + rows)],
        "pes-section", title="Who it's for", padding=box(100, 0, 110, 0))


def block_contact_cards(ids, b):
    """Call / Visit / Email cards – each whole card is a link (tel:, map, mailto:)."""
    n = len(b["cards"])
    cols = [column(ids, round(100 / n, 3),
                   [icon_box(ids, c["icon"], "pes-contact-card", c["title"], c["text"], link=c.get("url", ""))])
            for c in b["cards"]]
    return section(ids, cols, "pes-section pes-contact-cards", title="Contact cards",
                   gap="extended", structure=f"{n}0", padding=box(70, 0, 40, 0))


def block_form(ids, b):
    """Text + checklist | a panel holding an HTML widget for the GoHighLevel form embed."""
    copy = column(ids, 42, [
        heading(ids, b["kicker"], "p", "pes-eyebrow"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        text(ids, b["text"]),
        heading(ids, b["list_title"], "h3", "pes-subhead"),
        icon_list(ids, b["items"], "pes-checklist"),
    ] + ([heading(ids, b["note"], "p", "pes-hero-note pes-note-left")] if b.get("note") else []),
        content_position="center")
    placeholder = ('<!-- PASTE YOUR GOHIGHLEVEL FORM EMBED CODE HERE (replace this whole box) -->\n'
                   '<div class="pes-form-placeholder">GoHighLevel form goes here<br>'
                   '<small>Edit this HTML widget and paste the embed code from GoHighLevel</small></div>')
    form = column(ids, 58, [widget(ids, "html", "pes-form-embed", html=placeholder)], "pes-form-panel",
                  content_position="center")
    return section(ids, [copy, form], "pes-section pes-feature", title="Form – GoHighLevel embed",
                   _element_id="book-appointment",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(90, 0, 100, 0), padding_mobile=box(60, 0, 70, 0))


def block_map(ids, b):
    w = widget(ids, "google_maps", "pes-frame pes-map", address=b["address"], zoom=px(b.get("zoom", 12)),
               height=px(420), prevent_scroll="yes")
    return section(ids, [column(ids, 100, [
        heading(ids, b["kicker"], "p", "pes-eyebrow pes-center"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center"),
        text(ids, b["text"], "pes-lead pes-center"),
        w,
    ] + ([button(ids, b["button"], "pes-btn pes-btn-more pes-align-center")] if b.get("button") else []))],
        "pes-section", title="Map – Visit us", padding=box(80, 0, 100, 0))


def section_intro(ids, b):
    """Centred eyebrow + heading (+ optional lead) used at the top of grid sections."""
    out = [heading(ids, b["kicker"], "p", "pes-eyebrow pes-center"),
           heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center")]
    if b.get("text"):
        out.append(text(ids, b["text"], "pes-lead pes-center"))
    return out


def card_grid(ids, cols, gap="extended"):
    n = len(cols)
    return section(ids, cols, "pes-card-grid", inner=True, gap=gap, structure=f"{n}0")


def block_why_split(ids, b):
    """Why choose us – heading and stacked call-out boxes on the left, framed photo on the right."""
    boxes = [icon_box(ids, c["icon"], "pes-why-row", c["title"], c["text"], position="left", title_tag="h3")
             for c in b["cards"]]
    copy = column(ids, 55, [heading(ids, b["kicker"], "p", "pes-eyebrow"),
                            heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
                            text(ids, b["text"])] + boxes
                  + ([button(ids, b["button"], "pes-btn-solid")] if b.get("button") else []),
                  content_position="center")
    media = column(ids, 45, [image(ids, b.get("image"), frame_classes(b), b["title"], "img/video.jpg")],
                   content_position="center")
    return section(ids, [copy, media], "pes-section pes-feature", title="Why choose us",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0))


def block_why(ids, b):
    """Why choose us – icon cards in the angled gradient-border style."""
    cards = [column(ids, round(100 / len(b["cards"]), 3),
                    [icon_box(ids, c["icon"], "pes-contact-card pes-why-card", c["title"], c["text"])])
             for c in b["cards"]]
    tail = [button(ids, b["button"], "pes-btn-solid pes-align-center")] if b.get("button") else []
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)] + tail)],
                   "pes-section pes-why", title="Why choose us", padding=box(100, 0, 110, 0))


def block_team(ids, b):
    """Team – Elementor Pro Flip Box per person: headshot, name, title; bio on the back."""
    cards = []
    for m in b["members"]:
        img = {"image": {"url": m["image"], "id": "", "source": "library"}} if m.get("image") else {}
        w = widget(ids, "flip-box", "pes-team-card", graphic_element="image", image_size="full", **img,
                   title_text_a=m["name"], description_text_a=m["role"],
                   title_text_b=m["name"], description_text_b=m["bio"],
                   button_text=m.get("button", ""), link={"url": m.get("url", ""), "is_external": "",
                                                          "nofollow": "", "custom_attributes": ""},
                   link_click="button", height=px(480), flip_effect="flip", flip_direction="left",
                   background_a_background="classic", background_a_color="#232121",
                   background_b_background="classic", background_b_color="#121111")
        PREVIEW_SRC[w["id"]] = "img/placeholder.jpg"
        cards.append(column(ids, round(100 / len(b["members"]), 3), [w]))
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)])],
                   "pes-section pes-team", title="Team", padding=box(100, 0, 110, 0))


def info_card(ids, title, items, btn=None, note=None, width=33.333):
    """Dark card with gradient border: title, gold line, checklist, optional note and button."""
    widgets = [heading(ids, title, "h3", "pes-job-title"), icon_list(ids, items, "pes-checklist pes-card-list")]
    if note:
        widgets.append(text(ids, note, "pes-card-note"))
    if btn:
        widgets.append(button(ids, btn, "pes-btn-solid pes-btn-block"))
    return column(ids, width, widgets, "pes-job-card")


def block_jobs(ids, b):
    """Open positions – one card per role with requirements and an apply button."""
    n = len(b["jobs"])
    cards = [info_card(ids, j["title"], j["items"], j.get("button", b.get("button")), width=round(100 / n, 3))
             for j in b["jobs"]]
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)])],
                   "pes-section pes-jobs", title=b.get("label", "Open positions"), padding=box(100, 0, 110, 0),
                   _element_id="open-positions")


def block_licenses(ids, b):
    """Licenses – one card per state with what the company is licensed for."""
    n = len(b["states"])
    cards = [info_card(ids, st["state"], st["licenses"], note=st.get("note"), width=round(100 / n, 3))
             for st in b["states"]]
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)])],
                   "pes-section pes-licenses", title="Licenses", padding=box(100, 0, 60, 0))


def block_areas(ids, b):
    """Service areas – map-pin chips for the main towns / regions."""
    chips = widget(ids, "icon-list", "pes-area-list", view="inline", icon_list=[
        {"_id": ids(), "text": t, "selected_icon": fa("fas fa-map-marker-alt")} for t in b["areas"]])
    tail = [button(ids, b["button"], "pes-btn pes-btn-more pes-align-center")] if b.get("button") else []
    return section(ids, [column(ids, 100, section_intro(ids, b) + [chips] + tail)],
                   "pes-section pes-areas", title="Service areas", padding=box(60, 0, 110, 0))


def block_partners(ids, b):
    """Partners – logos scrolling in a continuous loop (Image Carousel; add logos to its gallery)."""
    logos = [{"id": "", "url": u} for u in b.get("logos", [])]
    w = widget(ids, "image-carousel", "pes-logo-marquee", carousel=logos, thumbnail_size="medium",
               slides_to_show="6", slides_to_show_tablet="4", slides_to_show_mobile="3",
               slides_to_scroll="1", navigation="none", image_stretch="no",
               autoplay="yes", autoplay_speed=0, pause_on_hover="no", pause_on_interaction="no",
               infinite="yes", speed=b.get("speed", 4000), image_spacing="custom",
               image_spacing_custom=px(48))
    PREVIEW_SRC[w["id"]] = len(b.get("logos", [])) or 8
    return section(ids, [column(ids, 100, section_intro(ids, b) + [w])],
                   "pes-section pes-partners", title="Partners – logo scroller", padding=box(60, 0, 60, 0))


def block_service_grid(ids, b):
    """Compact grid of the remaining services – each card links to its service page."""
    cards = [column(ids, round(100 / len(b["services"]), 3),
                    [icon_box(ids, c["icon"], "pes-contact-card pes-why-card pes-service-card",
                              c["title"], c["text"], link=c.get("url", ""))])
             for c in b["services"]]
    tail = [button(ids, b["button"], "pes-btn pes-btn-more pes-align-center")] if b.get("button") else []
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)] + tail)],
                   "pes-section", title=b.get("label", "More services"), padding=box(40, 0, 100, 0))


TOGGLE_JS = """<script>
(function () {
  function init(root) {
    var sec = root.closest('.pes-energy');
    if (!sec || sec.dataset.pesTabs) return;
    sec.dataset.pesTabs = '1';
    var btns = sec.querySelectorAll('.pes-toggle button');
    btns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        btns.forEach(function (b) { b.classList.toggle('is-active', b === btn); b.setAttribute('aria-selected', b === btn); });
        sec.querySelectorAll('.pes-tab-panel').forEach(function (p) {
          p.classList.toggle('is-active', p.classList.contains('pes-tab-' + btn.dataset.tab));
        });
        update();
      });
    });
    var more = sec.querySelector('.pes-more-toggle');
    function update() {
      if (!more) return;
      var hidden = sec.querySelectorAll('.pes-tab-panel.is-active.pes-tab-more').length;
      more.parentNode.style.display = hidden ? '' : 'none';
    }
    if (more) {
      more.addEventListener('click', function () {
        var open = sec.classList.toggle('is-expanded');
        more.setAttribute('aria-expanded', open);
        more.textContent = open ? more.dataset.less : more.dataset.more;
      });
    }
    update();
  }
  function run() { document.querySelectorAll('.pes-toggle').forEach(init); }
  // wait for the whole section (the See All button comes after this script)
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
  window.addEventListener('elementor/frontend/init', run);
})();
</script>"""


def service_card(ids, c, width):
    """Image, title, description; the title link stretches over the whole card."""
    link = {"url": c.get("url", ""), "is_external": "", "nofollow": "", "custom_attributes": ""}
    img = image(ids, c.get("image"), "pes-svc-img", c["title"], c.get("preview"))
    title = widget(ids, "heading", "pes-svc-title", title=c["title"], header_size="h3", link=link)
    return column(ids, width, [img, title, text(ids, c["text"], "pes-svc-text"),
                               heading(ids, "Learn More", "span", "pes-svc-more")], "pes-svc-card")


def block_energy_tabs(ids, b):
    """Energy management – toggle between two groups of linked service cards."""
    tabs = b["tabs"]
    btns = "".join(
        f'<button type="button" role="tab" data-tab="{t["key"]}" aria-selected="{"true" if i == 0 else "false"}"'
        f'{" class=\"is-active\"" if i == 0 else ""}>{t["label"]}</button>' for i, t in enumerate(tabs))
    toggle = widget(ids, "html", "pes-toggle-widget",
                    html=f'<div class="pes-toggle" role="tablist">{btns}</div>\n{TOGGLE_JS}')
    per = b.get("per_row", 3)
    panels = []
    for i, t in enumerate(tabs):
        cards = t["cards"]
        active = " is-active" if i == 0 else ""
        for r in range(0, len(cards), per):
            row = cards[r:r + per]
            more = " pes-tab-more" if r else ""
            label = f"Toggle – {t['label']} – " + ("featured" if not r else "more (shown by See All Services)")
            panels.append(section(ids, [service_card(ids, c, round(100 / per, 3)) for c in row],
                                  f'pes-tab-panel pes-tab-{t["key"]}{more}{active}', inner=True, title=label,
                                  gap="extended", structure=f"{len(row)}0"))
    more_btn = widget(ids, "html", "pes-more-widget", html=(
        '<div class="pes-more-wrap"><button type="button" class="pes-more-toggle" aria-expanded="false" '
        f'data-more="{b.get("more_label", "See All Services")}" data-less="{b.get("less_label", "Show Fewer Services")}">'
        f'{b.get("more_label", "See All Services")}</button></div>'))
    return section(ids, [column(ids, 100, section_intro(ids, b) + [toggle] + panels + [more_btn])],
                   "pes-section pes-energy", title="Energy management – Solutions / O&M toggle",
                   padding=box(100, 0, 110, 0))


def block_projects(ids, b):
    """Featured projects – photo, name, size and location, See Full Details."""
    cards = []
    for i, pr in enumerate(b["projects"]):
        img = image(ids, pr.get("image"), "pes-project-img", pr["title"],
                    ["img/frame-1.jpg", "img/frame-2.jpg", "img/frame-3.jpg"][i % 3])
        cards.append(column(ids, round(100 / len(b["projects"]), 3), [
            img,
            heading(ids, pr["title"], "h3", "pes-job-title"),
            text(ids, pr["meta"], "pes-card-note"),
            button(ids, {"text": "See Full Details", "url": pr.get("url", b.get("url", "/projects/"))},
                   "pes-btn pes-btn-more"),
        ], "pes-job-card pes-project-card"))
    tail = [button(ids, b["button"], "pes-btn-solid pes-align-center")] if b.get("button") else []
    return section(ids, [column(ids, 100, section_intro(ids, b) + [card_grid(ids, cards)] + tail)],
                   "pes-section", title="Featured projects", padding=box(100, 0, 110, 0))


FILTER_JS = """<script>
(function () {
  function init(bar) {
    if (bar.dataset.pesReady) return;
    bar.dataset.pesReady = '1';
    var sec = bar.closest('.pes-projects');
    bar.querySelectorAll('button').forEach(function (btn) {
      btn.addEventListener('click', function () {
        bar.querySelectorAll('button').forEach(function (b) {
          b.classList.toggle('is-active', b === btn); b.setAttribute('aria-pressed', b === btn);
        });
        apply();
      });
    });
    var sel = sec.querySelector('.pes-sector select');
    if (sel) sel.addEventListener('change', apply);
    function apply() {
      var on = bar.querySelector('button.is-active'), f = on ? on.dataset.filter : 'all';
      var x = sel ? sel.value : 'all', n = 0;
      sec.querySelectorAll('.pes-proj-card').forEach(function (card) {
        var show = (f === 'all' || card.classList.contains('pes-cat-' + f)) &&
                   (x === 'all' || card.classList.contains('pes-sec-' + x));
        card.classList.toggle('is-hidden', !show); if (show) n++;
      });
      var empty = sec.querySelector('.pes-proj-empty');
      if (empty) empty.hidden = n > 0;
    }
  }
  // links like /projects/#battery-storage open the page with that filter selected
  function fromHash() {
    var key = (location.hash || '').replace('#', '');
    if (!key) return;
    var btn = document.querySelector('.pes-filter button[data-filter="' + key + '"]');
    var opt = document.querySelector('.pes-sector option[value="' + key + '"]');
    if (opt) { opt.parentNode.value = key; opt.parentNode.dispatchEvent(new Event('change')); btn = opt.parentNode; }
    if (!btn) return;
    if (!opt) btn.click();
    var sec = btn.closest('.pes-projects');
    if (sec) setTimeout(function () { sec.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 60);
  }
  function run() { document.querySelectorAll('.pes-filter').forEach(init); fromHash(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
  window.addEventListener('elementor/frontend/init', run);
  window.addEventListener('hashchange', fromHash);
})();
</script>"""


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def project_card(ids, pr, cats, k):
    """Photo gallery (first photo shows, click opens all in the lightbox), category, title,
    short line(s), and a Project Details toggle (hidden when there is nothing more to say)."""
    types = pr.get("types") or [pr["category"]]
    pics = pr.get("images") or []
    gallery = widget(ids, "image-gallery", "pes-proj-gallery",
                     wp_gallery=[{"id": "", "url": u} for u in pics], thumbnail_size="large",
                     gallery_columns="1", gallery_link="file", open_lightbox="yes", gallery_rand="")
    PREVIEW_SRC[gallery["id"]] = pr.get("preview") or pics
    if "facts" in pr:  # [[label, value], ...] – only the fields we actually have
        details = ('<ul class="pes-proj-facts">' + "".join(f"<li><strong>{l}:</strong> {v}</li>" for l, v in pr["facts"])
                   + "</ul>" + (f'<p>{pr["description"]}</p>' if pr.get("description") else "")
                   + (f'<p><a class="pes-proj-link" href="{pr["link"]["url"]}">{pr["link"]["text"]} &rarr;</a></p>'
                      if pr.get("link") else ""))
    else:
        details = (f'<ul class="pes-proj-facts"><li><strong>Size:</strong> {pr["size"]}</li>'
                   f'<li><strong>Location:</strong> {pr["location"]}</li></ul><p>{pr["description"]}</p>')
    body = [gallery, heading(ids, pr.get("label") or cats[types[0]], "p", "pes-proj-cat"),
            heading(ids, pr["title"], "h3", "pes-proj-title"), text(ids, pr["summary"], "pes-proj-summary")]
    if pr.get("spec"):
        body.append(text(ids, pr["spec"], "pes-proj-spec"))
    if pr.get("facts") != []:
        body.append(widget(ids, "toggle", "pes-proj-toggle", tabs=[{"_id": ids(), "tab_title": pr.get("toggle", "See Project Details"),
                    "tab_content": details}], selected_icon=fa("fas fa-chevron-down"),
                    selected_active_icon=fa("fas fa-chevron-up"), icon_align="right", title_html_tag="div"))
    classes = " ".join(f"pes-cat-{t}" for t in types) + "".join(f" pes-sec-{x}" for x in pr.get("sectors", []))
    if pr.get("images") and "types" in pr:
        classes += f" pes-photos-{min(len(pics), 9)}"
    return column(ids, 33.333, body, f"pes-proj-card {classes}")


def block_project_gallery(ids, b):
    """Projects page – category filter bar over a grid of project cards (rows of three)."""
    cats = {c["key"]: c["label"] for c in b["categories"]}
    btns = '<button type="button" class="is-active" data-filter="all" aria-pressed="true">All</button>' + "".join(
        f'<button type="button" data-filter="{c["key"]}" aria-pressed="false">{c["label"]}</button>'
        for c in b["categories"])
    sec = ""
    if b.get("sectors"):
        opts = '<option value="all">All sectors</option>' + "".join(
            f'<option value="{x["key"]}">{x["label"]}</option>' for x in b["sectors"])
        sec = (f'<label class="pes-sector"><span>Industry:</span><select aria-label="Filter projects by industry">{opts}</select>'
               f'{fa_svg("fas fa-chevron-down", "pes-sector-ico")}</label>'
               '<p class="pes-proj-empty" hidden>No projects match these filters yet.</p>')
    bar = widget(ids, "html", "pes-filter-widget", html=f'<div class="pes-filter" role="group" aria-label="Filter projects">{btns}</div>{sec}\n{FILTER_JS}')
    cards = [project_card(ids, pr, cats, k) for k, pr in enumerate(b["projects"])]
    rows = [section(ids, cards[i:i + 3], "pes-proj-row" + (" pes-proj-row-short" if len(cards[i:i + 3]) < 3 else ""),
                    inner=True, gap="extended", structure=f"{len(cards[i:i + 3])}0",
                    title="Projects row (3 cards)") for i in range(0, len(cards), 3)]
    return section(ids, [column(ids, 100, section_intro(ids, b) + [bar] + rows, "pes-proj-grid")],
                   "pes-section pes-projects", title="Projects – filter + cards", padding=box(90, 0, 110, 0))


def block_posts(ids, b):
    """Latest blog posts – Elementor Pro Posts widget, pulls the newest posts automatically."""
    w = widget(ids, "posts", "pes-posts", _skin="classic", classic_columns="3", classic_columns_mobile="1",
               classic_posts_per_page=b.get("count", 3), classic_thumbnail="top", classic_title_tag="h3",
               classic_excerpt_length=20, classic_meta_data=["date"], classic_read_more_text="Read More",
               classic_show_read_more="yes", posts_post_type="post",
               **({"posts_exclude": ["current_post"]} if b.get("exclude_current") else {}))
    tail = [button(ids, b["button"], "pes-btn pes-btn-more pes-align-center")] if b.get("button") else []
    return section(ids, [column(ids, 100, section_intro(ids, b) + [w] + tail)],
                   "pes-section", title="Latest from the blog", padding=box(100, 0, 110, 0))


def block_blog_grid(ids, b):
    """Blog page – every post in a three-column grid with numbered pages."""
    w = widget(ids, "posts", "pes-posts pes-posts-archive", _skin="classic", classic_columns="3",
               classic_columns_tablet="2", classic_columns_mobile="1",
               classic_posts_per_page=b.get("per_page", 9), classic_thumbnail="top", classic_title_tag="h2",
               classic_excerpt_length=22, classic_meta_data=["date"], classic_read_more_text="Read More",
               classic_show_read_more="yes", posts_post_type="post", pagination_type="numbers_and_prev_next",
               pagination_prev_label="« Previous", pagination_next_label="Next »", pagination_page_limit=10,
               nothing_found_message="New posts are on the way. Check back soon!")
    return section(ids, [column(ids, 100, section_intro(ids, b) + [w])],
                   "pes-section", title="Blog – all posts", padding=box(90, 0, 110, 0))


DYN_FEATURED = '[elementor-tag id="" name="post-featured-image" settings="%7B%7D"]'


def block_post_hero(ids, b):
    """Single post hero – the post's featured image as the background, category, title, date and author."""
    cat = widget(ids, "post-info", "pes-post-cat", view="inline", icon_list=[
        {"_id": ids(), "type": "terms", "taxonomy": "category", "show_icon": "none", "link": "yes"}])
    meta = widget(ids, "post-info", "pes-post-meta", view="inline", icon_list=[
        {"_id": ids(), "type": "date", "selected_icon": fa("far fa-calendar-alt")},
        {"_id": ids(), "type": "author", "selected_icon": fa("far fa-user"), "link": ""}])
    title = widget(ids, "theme-post-title", "pes-h1 pes-post-title", header_size="h1")
    return section(ids, [column(ids, 100, [cat, title, meta])],
                   "pes-section pes-hero pes-hero-center pes-post-hero", title="Post hero (featured image)",
                   height="min-height", custom_height=px(b.get("height", 520)),
                   custom_height_mobile=px(420), column_position="middle", padding=box(80, 0, 70, 0),
                   background_background="classic", background_position="center center",
                   background_size="cover", __dynamic__={"background_image": DYN_FEATURED},
                   background_overlay_background="classic", background_overlay_color="rgba(12,12,14,0.72)")


def block_post_body(ids, b):
    """Single post body – the article, share buttons and next/previous on the left; a booking
    card and recent posts in the sidebar."""
    article = column(ids, 66, [
        widget(ids, "theme-post-content", "pes-article"),
        heading(ids, "Share This Post", "p", "pes-eyebrow pes-share-label"),
        widget(ids, "share-buttons", "pes-share", share_buttons=[
            {"_id": ids(), "button": "facebook"}, {"_id": ids(), "button": "linkedin"},
            {"_id": ids(), "button": "twitter"}, {"_id": ids(), "button": "email"}],
            view="icon", skin="flat", shape="square", columns="0", alignment="left"),
        widget(ids, "post-navigation", "pes-post-nav", show_label="yes", prev_label="Previous Post",
               next_label="Next Post", show_arrow="yes", show_title="yes", show_borders=""),
    ], "pes-article-col")
    side = column(ids, 34, [
        widget(ids, "heading", "pes-side-title", title=b["card_title"], header_size="h3"),
        text(ids, b["card_text"], "pes-side-text"),
        button(ids, b["button"], "pes-btn-solid pes-btn-block"),
        heading(ids, "Recent Posts", "h3", "pes-side-title pes-side-recent"),
        widget(ids, "posts", "pes-side-posts", _skin="classic", classic_columns="1", classic_posts_per_page=4,
               classic_thumbnail="left", classic_item_ratio=px(0.75), classic_image_width=px(34, "%"),
               classic_title_tag="h4", classic_excerpt_length=0, classic_show_excerpt="",
               classic_meta_data=["date"], classic_show_read_more="", posts_post_type="post",
               posts_exclude=["current_post"]),
    ], "pes-post-sidebar")
    return section(ids, [article, side], "pes-section", title="Post body + sidebar", gap="wider",
                   structure="20", padding=box(80, 0, 90, 0))


def link_list(ids, items, classes, fa_class=None):
    """Icon List where every row is a link: items are (text, url) pairs."""
    rows = []
    for t, u in items:
        row = {"_id": ids(), "text": t, "link": {"url": u, "is_external": "", "nofollow": "", "custom_attributes": ""}}
        row["selected_icon"] = fa(fa_class) if fa_class else {"value": "", "library": ""}
        rows.append(row)
    return widget(ids, "icon-list", classes, icon_list=rows)


def block_footer_trust(ids, b):
    """Footer trust strip – warranty / credential badges in a row."""
    n = len(b["badges"])
    cols = []
    for x in b["badges"]:
        if x.get("badge_image") is not None:  # the real warranty badge artwork
            w = image(ids, x["badge_image"], "pes-trust-img", x["title"], x.get("preview"))
            w["settings"]["link"] = {"url": x.get("url", ""), "is_external": "", "nofollow": "", "custom_attributes": ""}
            w["settings"]["link_to"] = "custom" if x.get("url") else "none"
        else:
            w = icon_box(ids, x["icon"], "pes-trust-badge", x["title"], x["text"], position="left", title_tag="p")
        cols.append(column(ids, round(100 / n, 3), [w], content_position="center"))
    return section(ids, cols, "pes-footer-trust", title="Footer – warranty strip", structure=f"{n}0",
                   gap="extended", column_position="middle", padding=box(34, 0, 34, 0))


def block_footer_main(ids, b):
    """Footer columns – brand | solutions | O&M + company | contact."""
    brand = column(ids, 28, [
        image(ids, b.get("logo"), "pes-footer-logo", "Porter Energy Systems", "img/logo.png"),
        text(ids, b["blurb"], "pes-footer-blurb"),
        widget(ids, "social-icons", "pes-footer-social", shape="square", align="left", social_icon_list=[
            {"_id": ids(), "social_icon": fa(x["icon"].replace("fas ", "fab ")) | {"library": "fa-brands"},
             "link": {"url": x["url"], "is_external": "on", "nofollow": "", "custom_attributes": ""}}
            for x in b["social"]]),
    ], "pes-footer-col")
    cols = [brand]
    for group in b["columns"]:
        w = []
        for k, (title, links) in enumerate(group):
            w.append(heading(ids, title, "h4", "pes-footer-title" + (" pes-footer-title-2" if k else "")))
            w.append(link_list(ids, [tuple(x) for x in links], "pes-footer-links"))
        cols.append(column(ids, 23, w, "pes-footer-col"))
    contact = column(ids, 26, [
        heading(ids, b["contact_title"], "h4", "pes-footer-title"),
        link_list(ids, [(t, u) for t, u, _ in b["contact"]], "pes-footer-contact"),
        button(ids, b["button"], "pes-btn-solid pes-footer-btn"),
    ], "pes-footer-col")
    # contact icons differ per row
    for row, (_, _, ic) in zip(contact["elements"][1]["settings"]["icon_list"], b["contact"]):
        row["selected_icon"] = fa(ic)
    cols.append(contact)
    return section(ids, cols, "pes-footer-main", title="Footer – columns", structure="40", gap="extended",
                   padding=box(70, 0, 50, 0), padding_mobile=box(50, 0, 30, 0))


def block_footer_bottom(ids, b):
    """Footer bottom bar – copyright + legal links | credit."""
    left = column(ids, 60, [text(ids, b["left"], "pes-footer-legal")], content_position="center")
    right = column(ids, 40, [text(ids, b["right"], "pes-footer-legal pes-footer-credit")], content_position="center")
    return section(ids, [left, right], "pes-footer-bottom", title="Footer – bottom bar", structure="20",
                   column_position="middle", padding=box(18, 0, 18, 0))


def block_testimonials(ids, b):
    return section(ids, [column(ids, 100, (
        [heading(ids, b["kicker"], "p", "pes-eyebrow pes-center")] if b.get("kicker") else []) + [
        heading(ids, b["title"], "h2", "pes-title-circuit"),
        widget(ids, "shortcode", "pes-reviews", shortcode=b["shortcode"]),
    ])], "pes-section", title="Testimonials", padding=box(90, 0, 60, 0),
        **(bg_image(b["image"], b.get("overlay", "rgba(16,16,17,0.82)")) if b.get("image") else {}))


def block_faq(ids, b):
    return section(ids, [column(ids, 100, ([
        heading(ids, b["kicker"], "p", "pes-eyebrow pes-center")] if b.get("kicker") else []) + [
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center"),
        accordion(ids, b["items"], "pes-faq"),
    ])], "pes-section", title="FAQs", content_width=px(960), padding=box(60, 0, 120, 0))


def block_cta(ids, b):
    return section(
        ids,
        [
            column(ids, 70, [icon_box(ids, "far fa-calendar-alt", "pes-cta-box", b["title"],
                                      b["subtitle"], position="left", title_tag="h2")],
                   content_position="center"),
            column(ids, 30, [button(ids, b["button"], "pes-btn-pill pes-align-right")],
                   content_position="center"),
        ],
        "pes-cta",
        title="CTA – Schedule a consultation",
        structure="20",
        column_position="middle",
        padding=box(48, 0, 48, 0),
    )


def block_header(ids, b):
    return section(
        ids,
        [
            column(ids, 16, [image(ids, b.get("logo"), "pes-logo", "Porter Energy Systems"),
                             widget(ids, "html", "pes-header-styles",
                                    html=f"<style>\n{header_css()}\n</style>")],
                   content_position="center", _inline_size_tablet=30, _inline_size_mobile=42),
            # Elementor Pro Nav Menu: full menu on desktop, hamburger + dropdown on tablet and phone.
            # It shows the site's first menu until another one is picked in the widget.
            column(ids, 62, [widget(ids, "nav-menu", "pes-nav", layout="horizontal", pointer="none",
                                    submenu_icon=fa("fas fa-chevron-down"), dropdown="tablet",
                                    toggle="burger", toggle_align="right", full_width="",
                                    text_align="aside")],
                   "pes-nav-col", content_position="center", _inline_size_tablet=20, _inline_size_mobile=18),
            column(ids, 22, [button(ids, b["button"], "pes-btn-solid pes-align-right")],
                   "pes-header-cta", _inline_size_tablet=50, _inline_size_mobile=40),
        ],
        "pes-header",
        title="Header",
        layout="full_width",
        structure="30",
        column_position="middle",
        padding=box(6, 40, 6, 40),
        padding_mobile=box(6, 12, 6, 12),
    )


HEADER_KEYS = ("pes-header", "pes-nav", "pes-logo", "pes-btn-solid", "pes-align-right",
               "elementor-location-header", ":is(.pes-btn, .pes-btn-solid")


def header_css():
    """Only the header's rules (plus the colour variables), so the header template is
    self-contained: it looks right even if Site Settings holds an older stylesheet."""
    css = re.sub(r"/\*.*?\*/", "", CSS_FILE.read_text(), flags=re.S)
    css = re.sub(r"@import url\([^)]*\);", "", css)
    out, i = [], 0

    def rules(text):  # split top-level "selector { body }" chunks
        chunks, depth, start = [], 0, 0
        for j, ch in enumerate(text):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    chunks.append(text[start:j + 1].strip())
                    start = j + 1
        return chunks

    for chunk in rules(css):
        head = chunk[:chunk.index("{")]
        if head.strip().startswith("@media"):
            inner = [r for r in rules(chunk[chunk.index("{") + 1:-1])
                     if any(k in r[:r.index("{")] for k in HEADER_KEYS) or r.startswith(":root")]
            if inner:
                out.append(head.strip() + " {\n" + "\n".join(inner) + "\n}")
        elif head.strip() == ":root" or any(k in head for k in HEADER_KEYS):
            out.append(chunk)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Service & Maintenance (one page, three jump-linked service sections)
# ---------------------------------------------------------------------------
def anchor(b):
    """Section id for jump links (#solar-service-support …)."""
    return {"_element_id": b["anchor"]} if b.get("anchor") else {}


def block_jump(ids, b):
    """'Find the right service' – three angled cards; each whole card jumps to its section."""
    cols = []
    for c in b["cards"]:
        desc = f'<span class="pes-jump-aud">{c["audience"]}</span>{c["text"]}'
        cols.append(column(ids, round(100 / len(b["cards"]), 3), [
            heading(ids, c["number"], "span", "pes-jump-num"),
            icon_box(ids, c["icon"], "pes-contact-card pes-jump-card", c["title"], desc,
                     position="left", link="#" + c["anchor"]),
        ], "pes-jump-col"))
    return section(ids, [column(ids, 100, [
        heading(ids, f'<span>{two_tone(b["title"], b.get("accent"))}</span>', "h2", "pes-title-circuit"),
        card_grid(ids, cols),
    ])], "pes-section pes-jump" + (" pes-jump-pop" if b.get("pop") else ""),
        title="Find the right service – jump links", padding=box(80, 0, 90, 0))


def block_service(ids, b):
    """One core service: big number, audience eyebrow, two-tone heading, text, checklist, CTA | photo."""
    reverse = b.get("layout") == "image-left"
    copy = column(ids, 52, [
        heading(ids, b["number"], "span", "pes-svc-num"),
        heading(ids, b["kicker"], "p", "pes-eyebrow"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        text(ids, b["text"]),
        icon_list(ids, b["items"], "pes-checklist pes-checklist-diamond", "fas fa-check"),
        button(ids, b["button"], "pes-btn-solid"),
    ], content_position="center")
    media = column(ids, 48, [image(ids, b["image"], frame_classes(b) + " pes-svc-photo", b.get("alt", b["title"]))],
                   content_position="center")
    return section(ids, [media, copy] if reverse else [copy, media],
                   "pes-section pes-feature pes-svc-section" + (" pes-feature-reverse" if reverse else ""),
                   title=f"Service – {b['title']} {b.get('accent', '')}".strip(),
                   gap="wider", structure="20", column_position="middle",
                   padding=box(120, 0, 110, 0), padding_mobile=box(80, 0, 70, 0), **anchor(b))


def block_info_cards(ids, b):
    """Optional heading + lead, then cards (eyebrow title + text, optional link), note and button."""
    n = len(b["cards"])
    per = b.get("per_row", n)
    cols = [column(ids, round(100 / per, 3), [
        icon_box(ids, c.get("icon", "fas fa-solar-panel"), "pes-contact-card pes-info-card",
                 c["title"], c["text"], position="top", link=c.get("url", ""))]) for c in b["cards"]]
    head = []
    if b.get("kicker"):
        head.append(heading(ids, b["kicker"], "p", "pes-eyebrow pes-center"))
    if b.get("title"):
        head.append(heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center"))
    if b.get("text"):
        head.append(text(ids, b["text"], "pes-lead pes-center"))
    tail = [heading(ids, b["note"], "p", "pes-info-note pes-center")] if b.get("note") else []
    tail += [button(ids, b["button"], "pes-btn-solid pes-align-center")] if b.get("button") else []
    grids = [card_grid(ids, cols[i:i + per]) for i in range(0, n, per)]
    return section(ids, [column(ids, 100, head + grids + tail)],
                   "pes-section pes-info" + (" pes-info-pop" if b.get("pop") else "")
                   + (" " + b["classes"] if b.get("classes") else ""),
                   title=b.get("label", "Info cards"), padding=box(*b.get("padding", (90, 0, 100, 0))),
                   **(bg_image(b["image"], b.get("overlay", "rgba(16,16,17,0.82)")) if b.get("image") else {}),
                   **anchor(b))


def block_explainer(ids, b):
    """'What are …?' – eyebrow, heading, paragraphs, myth cards | framed photo, caption, button."""
    myths = section(ids, [
        column(ids, 50, [heading(ids, m["label"], "span", "pes-myth-label"),
                         heading(ids, m["title"], "h3", "pes-h4 pes-accent-title"),
                         text(ids, m["text"])], "pes-myth")
        for m in b["points"]], "pes-points pes-myths", inner=True, gap="default", structure="20")
    copy = column(ids, 56, [
        heading(ids, b["kicker"], "p", "pes-eyebrow"),
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
    ] + [text(ids, t) for t in b["paragraphs"]] + [
        heading(ids, b["points_title"], "h3", "pes-subhead"),
        myths,
    ], content_position="center")
    media = column(ids, 44, [
        image(ids, b["image"], frame_classes(b, "blue"), b.get("alt", b["title"])),
        heading(ids, b["caption"], "p", "pes-photo-caption"),
    ] + ([button(ids, b["button"], "pes-btn pes-btn-more")] if b.get("button") else []),
        content_position="center")
    return section(ids, [copy, media], "pes-section pes-feature", title="Explainer – " + b["title"],
                   gap="wider", structure="20", column_position="middle",
                   padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0), **anchor(b))


def block_checklist_split(ids, b):
    """Framed photo | two-tone heading, subhead, text, checklist and CTA."""
    media = column(ids, 45, [image(ids, b["image"], frame_classes(b), b.get("alt", b["title"]))],
                   content_position="center")
    copy = column(ids, 55, [
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2"),
        heading(ids, b["subtitle"], "h3", "pes-subhead"),
        text(ids, b["text"]),
        icon_list(ids, b["items"], "pes-checklist"),
        button(ids, b["button"], "pes-btn-solid"),
    ], content_position="center")
    return section(ids, [media, copy], "pes-section pes-feature pes-feature-reverse",
                   title=b.get("label", "Checklist + photo"), gap="wider", structure="20",
                   column_position="middle", padding=box(110, 0, 110, 0), padding_mobile=box(70, 0, 70, 0))


def block_gallery(ids, b):
    """Photo gallery – framed photos with captions, one row (two per row on phones)."""
    n = len(b["photos"])
    per = b.get("per_row", n)
    pop = b.get("pop")
    cols = []
    for ph in b["photos"]:
        if pop:  # photo cards: even photos, caption bar with an icon, hover lift
            body = [image(ids, ph["url"], "pes-gallery-img", ph["caption"]),
                    widget(ids, "html", "pes-gallery-bar", html=(
                        f'<div class="pes-gallery-bar-in"><span class="pes-gallery-ico">{fa_svg(ph["icon"])}</span>'
                        f'<span class="pes-gallery-bar-txt">{ph["caption"]}</span></div>'))]
            cls = "pes-gallery-item pes-gallery-card"
        else:
            body = [image(ids, ph["url"], "pes-frame pes-gallery-img", ph["caption"]),
                    heading(ids, ph["caption"], "p", "pes-gallery-cap")]
            cls = "pes-gallery-item"
        cols.append(column(ids, round(100 / per, 3), body, cls, _inline_size_mobile=100 if pop else 50))
    return section(ids, [column(ids, 100, [
        heading(ids, f'<span>{two_tone(b["title"], b.get("accent"))}</span>', "h2", "pes-title-circuit"),
        text(ids, b["text"], "pes-lead pes-center"),
    ] + [section(ids, cols[i:i + per], "pes-gallery" + (" pes-gallery-row-short" if len(cols[i:i + per]) < per else ""),
                 inner=True, gap="narrow", structure=f"{len(cols[i:i + per])}0") for i in range(0, n, per)] + ([button(ids, b["button"], "pes-btn pes-btn-more pes-align-center")] if b.get("button") else []))],
        "pes-section pes-gallery-section" + (" pes-gallery-pop" if pop else ""), title="Gallery – " + b["title"],
        padding=box(100, 0, 110, 0), **anchor(b))



# ---------------------------------------------------------------------------
# Solution pages (Commercial Solar, Residential, Battery Storage, Electrical, Utility-Scale)
# ---------------------------------------------------------------------------
def head_widgets(ids, b, center=True):
    """Optional eyebrow, two-tone h2 and lead – centred or left-aligned."""
    c = " pes-center" if center else ""
    out = []
    if b.get("kicker"):
        out.append(heading(ids, b["kicker"], "p", "pes-eyebrow" + c))
    if b.get("title"):
        out.append(heading(ids, two_tone(b["title"], b.get("accent")), "h2",
                           "pes-h2" + (" pes-h2-mixed pes-center" if center else "")))
    for t in ([b["text"]] if isinstance(b.get("text"), str) else b.get("text", [])):
        out.append(text(ids, t, "pes-lead pes-center" if center else "pes-body"))
    return out


def buttons(ids, b, align=""):
    """button (solid) + button2 (outline) side by side."""
    out = []
    if b.get("button"):
        out.append(button(ids, b["button"], "pes-btn-solid" + (f" pes-align-{align}" if align else "")))
    if b.get("button2"):
        out.append(button(ids, b["button2"], "pes-btn" + (f" pes-align-{align}" if align else "")))
    if len(out) > 1:
        for w in out:
            w["settings"]["_css_classes"] += " pes-btn-inline"
            w["settings"]["_element_width"] = "auto"
    return out


def diamonds(ids, items, classes="pes-checklist"):
    """Bullet list in the site's style: orange check marks."""
    return icon_list(ids, items, classes, "fas fa-check")


def block_hero_split(ids, b):
    """Hero – copy on the left, framed equipment photo on the right."""
    copy = column(ids, 55, [heading(ids, two_tone(b["title"], b.get("accent")), "h1", "pes-h1")]
                  + ([heading(ids, b["tagline"], "p", "pes-hero-tag")] if b.get("tagline") else [])
                  + [text(ids, b["text"], "pes-lead")] + buttons(ids, b)
                  + ([heading(ids, b["note"], "p", "pes-hero-link")] if b.get("note") else []),
                  content_position="center")
    media = column(ids, 45, [image(ids, b["image"], frame_classes(b) + " pes-hero-photo", b.get("alt", b["title"]))],
                   content_position="center")
    return section(ids, [copy, media], "pes-section pes-hero pes-hero-split", title="Hero",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(150, 0, 90, 0), padding_mobile=box(120, 0, 60, 0),
                   **bg_image(b.get("bg"), "rgba(16,16,17,0.9)"))


def stat_widgets(ids, s):
    """Figure + label. A number ("20+", "~25") counts up from 0 (Elementor Counter widget)."""
    m = re.fullmatch(r"(\D*)(\d+)(\D*)", s["value"])
    if m:
        num = widget(ids, "counter", "pes-stat-num pes-stat-counter", starting_number=0,
                     ending_number=int(m.group(2)), prefix=m.group(1), suffix=m.group(3),
                     duration=2000, thousand_separator="", title="")
    else:
        num = heading(ids, s["value"], "p", "pes-stat-num")
    out = ([widget(ids, "html", "pes-stat-ico", html=f'<span class="pes-stat-ico-in">{fa_svg(s["icon"])}</span>')] if s.get("icon") else []) + [num] + ([heading(ids, s["label"], "p", "pes-stat-label")] if s.get("label") else [])
    if s.get("sub"):
        out.append(heading(ids, s["sub"], "p", "pes-stat-sub"))
    return out


def block_stats(ids, b):
    """Credibility strip – big gradient figures with labels; optional copy + button on the left."""
    n = len(b["items"])
    cols = [column(ids, round(100 / n, 3), stat_widgets(ids, s), "pes-stat") for s in b["items"]]
    if not b.get("title"):
        return section(ids, cols, "pes-section pes-stats" + (" pes-stats-4" if n >= 4 else ""), title="Credibility strip", structure=f"{n}0",
                       gap="no", padding=box(34, 0, 34, 0))
    copy = column(ids, 55, head_widgets(ids, b, center=False) + buttons(ids, b), content_position="center")
    figs = column(ids, 45, [section(ids, cols, "pes-stats pes-stats-inline" + (" pes-stat-tiles" if b.get("tiles") else ""),
                                    inner=True, gap="narrow" if b.get("tiles") else "no",
                                    structure=f"{n}0")], content_position="center")
    return section(ids, [copy, figs], "pes-section pes-feature", title=b.get("label", "Experience"),
                   gap="wider", structure="20", column_position="middle",
                   padding=box(90, 0, 90, 0), padding_mobile=box(60, 0, 60, 0))


COUNTDOWN_JS = """<script>
(function () {
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function etDate(d) { return new Intl.DateTimeFormat('en-CA', {timeZone: 'America/New_York'}).format(d); }
  function start(box) {
    if (box.dataset.ready) return; box.dataset.ready = '1';
    var end = new Date(box.dataset.end).getTime(), last = box.dataset.lastDay;
    var f = {}; ['d', 'h', 'm', 's'].forEach(function (k) { f[k] = box.querySelector('[data-u="' + k + '"]'); });
    var flag = box.querySelector('.pes-cd-flag');
    function tick() {
      var now = new Date(), left = Math.max(0, end - now.getTime());
      if (!left) { box.classList.add('is-past'); box.querySelector('.pes-cd-grid').innerHTML =
        '<p class="pes-cd-expired">' + box.dataset.expired + '</p>'; clearInterval(timer); return; }
      var t = Math.floor(left / 1000);
      f.d.textContent = Math.floor(t / 86400); f.h.textContent = pad(Math.floor(t % 86400 / 3600));
      f.m.textContent = pad(Math.floor(t % 3600 / 60)); f.s.textContent = pad(t % 60);
      if (etDate(now) === last) flag.hidden = false;
    }
    var timer = setInterval(tick, 1000); tick();
  }
  function run() { document.querySelectorAll('.pes-countdown').forEach(start); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
  window.addEventListener('elementor/frontend/init', run);
})();
</script>"""


def block_countdown(ids, b):
    """Tax-credit window – a live countdown (days / hours / minutes / seconds, Eastern Time)."""
    import datetime
    y, m, d = map(int, b["deadline"].split("-"))
    end = datetime.date(y, m, d) + datetime.timedelta(days=1)  # counts to the end of the deadline day
    days = (end - datetime.date.today()).days
    units = "".join(f'<div class="pes-cd-unit"><span class="pes-cd-num" data-u="{k}">{v}</span>'
                    f'<span class="pes-cd-lab">{lab}</span></div>'
                    for k, v, lab in (("d", days, "Days"), ("h", "00", "Hours"), ("m", "00", "Minutes"), ("s", "00", "Seconds")))
    counter = widget(ids, "html", "pes-countdown-widget", html=(
        f'<div class="pes-countdown" data-end="{end:%Y-%m-%d}T00:00:00-05:00" data-last-day="{b["deadline"]}" '
        f'data-expired="{html.escape(b["expired"])}">'
        f'<p class="pes-cd-flag" hidden>Deadline today</p>'
        f'<div class="pes-cd-grid">{units}</div>'
        f'<p class="pes-cd-caption">{fa_svg("far fa-clock")} Until {b["deadline_label"]}</p></div>\n{COUNTDOWN_JS}'))
    copy = column(ids, 46, [heading(ids, b["subtitle"], "h3", "pes-h4 pes-accent-title pes-cd-title"),
                            text(ids, b["body"]), heading(ids, b["note"], "p", "pes-countdown-note")],
                  "pes-cd-copy", content_position="center")
    row = section(ids, [column(ids, 54, [counter], content_position="center"), copy],
                  "pes-countdown-row", inner=True, gap="wider", structure="20", column_position="middle")
    return section(ids, [column(ids, 100, head_widgets(ids, b, center=False) + [row])],
                   "pes-section pes-countdown-section", title="Tax credit countdown",
                   padding=box(100, 0, 100, 0), padding_mobile=box(70, 0, 70, 0))


def block_split(ids, b):
    """Framed photo (+ caption / link) beside eyebrow, heading, text, list or feature rows, buttons."""
    img_left = b.get("layout", "image-left") == "image-left"
    copy = head_widgets(ids, {k: v for k, v in b.items() if k != "text"}, center=False)
    if b.get("subtitle"):
        copy.append(heading(ids, b["subtitle"], "h3", "pes-subhead"))
    copy += [text(ids, t) for t in ([b["text"]] if isinstance(b.get("text"), str) else b.get("text", []))]
    if b.get("list_title"):
        copy.append(heading(ids, b["list_title"], "p", "pes-list-title"))
    if b.get("metrics"):
        icons = b.get("metric_icons", ["fas fa-piggy-bank", "fas fa-hourglass-half", "fas fa-chart-line"])
        copy.append(widget(ids, "html", "pes-metrics-widget", html='<div class="pes-metrics">' + "".join(
            f'<div class="pes-metric"><span class="pes-metric-ico">{fa_svg(icons[i % len(icons)])}</span>'
            f'<span class="pes-metric-txt">{m}</span></div>' for i, m in enumerate(b["metrics"])) + "</div>"))
    if b.get("items"):
        copy.append(diamonds(ids, b["items"]))
    for f in b.get("features", []):
        copy.append(icon_box(ids, f.get("icon", "fas fa-bolt"), "pes-why-row", f["title"], f["text"],
                             position="left", title_tag="h3"))
    copy += buttons(ids, b)
    media_w = [image(ids, b["image"], frame_classes(b) + " pes-split-photo" + (" pes-photo-full" if b.get("image_full") else ""),
                     b.get("alt", b.get("title", "")))]
    if b.get("caption"):
        media_w.append(heading(ids, b["caption"], "p", "pes-photo-caption"))
    if b.get("media_button"):
        media_w.append(button(ids, b["media_button"], "pes-btn pes-btn-more"))
    media = column(ids, b.get("image_width", 45), media_w, content_position="center")
    copy_col = column(ids, 100 - b.get("image_width", 45), copy, content_position="center")
    return section(ids, [media, copy_col] if img_left else [copy_col, media],
                   "pes-section pes-feature" + (" pes-feature-reverse" if img_left else ""),
                   title=b.get("label", "Split – " + b.get("title", "")), gap="wider", structure="20",
                   column_position="middle", padding=box(100, 0, 100, 0), padding_mobile=box(70, 0, 70, 0),
                   **anchor(b))


def block_lead(ids, b):
    """Statement – heading and paragraphs, a button on the right (or centred below with "stacked")."""
    if b.get("stacked"):
        body = head_widgets(ids, b, center=True) + buttons(ids, b, "center")
        return section(ids, [column(ids, 100, body)], "pes-section pes-lead-section pes-lead-stacked",
                       title=b.get("label", "Statement"),
                       padding=box(90, 0, 80, 0), padding_mobile=box(60, 0, 50, 0))
    copy = head_widgets(ids, b, center=False)
    if b.get("list_title"):
        copy.append(heading(ids, b["list_title"], "p", "pes-list-title"))
    if b.get("items"):
        copy.append(diamonds(ids, b["items"]))
    copy = column(ids, b.get("width", 72), copy, content_position="center")
    btn_style = b["button"].get("style", "pes-btn pes-btn-more") + " pes-align-right"
    side = column(ids, 100 - b.get("width", 72),
                  ([image(ids, b["side_image"], frame_classes(b) + " pes-side-photo", b.get("alt", ""))]
                   if b.get("side_image") else [])
                  + [button(ids, b["button"], btn_style)]
                  + ([heading(ids, b["note"], "p", "pes-side-note")] if b.get("note") else []),
                  "pes-lead-side", content_position="center")
    return section(ids, [copy, side], "pes-section pes-lead-section", title=b.get("label", "Statement"),
                   gap="wider", structure="20", column_position="middle",
                   padding=box(90, 0, 80, 0), padding_mobile=box(60, 0, 50, 0))


def block_project_cards(ids, b):
    """Recent projects – the same cards as the Projects page (photo, category, title, details toggle)."""
    cats = {c["key"]: c["label"] for c in b["categories"]}
    cards = []
    for k, p in enumerate(b["projects"]):
        p = dict(p, preview=p.get("preview", p.get("images", [])))
        cards.append(project_card(ids, p, cats, k))
    row = section(ids, cards, "pes-proj-row", inner=True, gap="extended", structure=f"{len(cards)}0",
                  title="Projects row")
    return section(ids, [column(ids, 100, [
        heading(ids, f'<span>{two_tone(b["title"], b.get("accent"))}</span>', "h2", "pes-title-circuit"),
    ] + ([text(ids, b["text"], "pes-lead pes-center")] if b.get("text") else [])
        + [row] + buttons(ids, b, "center"), "pes-proj-grid")],
        "pes-section pes-projects pes-proj-section", title="Recent projects", padding=box(100, 0, 100, 0))


def block_industries(ids, b):
    """Industries we serve – diamond chips, three per row."""
    per = b.get("per_row", 3)
    cols = [column(ids, round(100 / per, 3), [diamonds(ids, b["items"][i::per], "pes-chips")])
            for i in range(per)]
    return section(ids, [column(ids, 100, [
        heading(ids, two_tone(b["title"], b.get("accent")), "h2", "pes-h2 pes-h2-mixed pes-center"),
        section(ids, cols, "pes-chip-grid", inner=True, gap="extended", structure=f"{per}0"),
    ])], "pes-section pes-industries", title="Industries we serve", padding=box(80, 0, 80, 0))


def block_text_panel(ids, b):
    """Heading and copy on the left, a highlighted panel (icon, title, text) on the right."""
    p = b["panel"]
    copy = column(ids, 58, head_widgets(ids, b, center=False), content_position="center")
    panel = column(ids, 42, [icon_box(ids, p.get("icon", "fas fa-map-marker-alt"), "pes-panel-head", p["title"], "",
                                      position="left", title_tag="h3"), text(ids, p["text"])], "pes-list-panel")
    return section(ids, [copy, panel], "pes-section pes-text-panel", title=b.get("label", "Text + panel"),
                   gap="wider", structure="20", column_position="middle",
                   padding=box(90, 0, 90, 0), padding_mobile=box(60, 0, 60, 0))


def block_timeline(ids, b):
    """Project timeline – big range, a Gantt chart of phases (stacks on phones), notes."""
    span = b["months"]
    ticks = "".join(f'<span style="left:{m / span * 100:.3f}%">{m}</span>' for m in range(0, span + 1, 2))
    rows = ""
    for i, p in enumerate(b["phases"], 1):
        left, width = p["start"] / span * 100, (p["end"] - p["start"]) / span * 100
        rows += (f'<li class="pes-tl-row{" is-long" if p.get("long") else ""}"><span class="pes-tl-n">{i}</span>'
                 f'<span class="pes-tl-name">{p["name"]}</span><span class="pes-tl-dur">{p["duration"]}</span>'
                 f'<span class="pes-tl-track"><span class="pes-tl-bar" style="left:{left:.3f}%;width:{width:.3f}%">'
                 f'</span></span></li>')
    chart = (f'<div class="pes-timeline"><div class="pes-tl-head"><span>{b["chart_label"]}</span>'
             f'<span>{b["axis_label"]}</span></div>'
             f'<div class="pes-tl-axis"><span class="pes-tl-spacer"></span><span class="pes-tl-ticks">{ticks}</span></div>'
             f'<ol class="pes-tl-rows">{rows}</ol>'
             f'<div class="pes-tl-axis pes-tl-end"><span class="pes-tl-spacer"></span><span class="pes-tl-ticks">'
             f'<span style="left:{b["pto_at"] / span * 100:.3f}%" class="pes-tl-pto">PTO</span></span></div></div>')
    top = section(ids, [
        column(ids, 36, [heading(ids, b["range"], "p", "pes-tl-range")], content_position="center"),
        column(ids, 64, [text(ids, b["range_text"])], content_position="center"),
    ], "pes-tl-top", inner=True, gap="extended", structure="20", column_position="middle")
    return section(ids, [column(ids, 100, head_widgets(ids, b, center=False) + [
        top, widget(ids, "html", "pes-timeline-widget", html=chart),
        text(ids, b["note"], "pes-tl-note"), heading(ids, b["after"], "p", "pes-tl-after"),
    ])], "pes-section pes-timeline-section", title="Project timeline", padding=box(90, 0, 90, 0))


def block_two_lists(ids, b):
    """Two diamond lists side by side (What you provide / What we evaluate), optional button."""
    if b.get("panels"):
        cols = [column(ids, 50, ([icon_box(ids, l.get("icon", "fas fa-clipboard-list"), "pes-panel-head", l["title"],
                                           "", position="left", title_tag="h3")] if l.get("title") else [])
                       + [diamonds(ids, l["items"])], "pes-list-panel") for l in b["lists"]]
    else:
        cols = [column(ids, 50, ([heading(ids, l["title"], "h3", "pes-list-title")] if l.get("title") else [])
                       + [diamonds(ids, l["items"])]) for l in b["lists"]]
    return section(ids, [column(ids, 100, head_widgets(ids, b, center=False) + [
        section(ids, cols, "pes-two-lists", inner=True, gap="extended", structure="20"),
    ] + buttons(ids, b))], "pes-section pes-lists-section" + (" " + b["classes"] if b.get("classes") else ""),
        title=b.get("label", "Two lists"), padding=box(90, 0, 90, 0),
        **(bg_image(b["image"], b.get("overlay", "rgba(16,16,17,0.84)")) if b.get("image") else {}))


def block_flow(ids, b):
    """How backup works – three boxes joined by arrows, then two Q&A columns."""
    steps = '<span class="pes-flow-arrow" aria-hidden="true"></span>'.join(
        f'<div class="pes-flow-box"><span class="pes-flow-ico">{fa_svg(s["icon"])}</span><strong>{s["title"]}</strong>'
        f'<span>{s["text"]}</span></div>' for s in b["steps"])
    qa = [column(ids, 50, [icon_box(ids, q.get("icon", "fas fa-question"), "pes-panel-head", q["q"], "",
                                    position="left", title_tag="h3"), text(ids, q["a"])], "pes-list-panel")
          for q in b["qa"]]
    return section(ids, [column(ids, 100, head_widgets(ids, b, center=False) + [
        widget(ids, "html", "pes-flow-widget", html=f'<div class="pes-flow">{steps}</div>'),
        section(ids, qa, "pes-flow-qa", inner=True, gap="extended", structure="20"),
    ])], "pes-section pes-flow-section", title="How it works – diagram", padding=box(90, 0, 90, 0))


def block_steps_split(ids, b):
    """Numbered steps beside a framed photo with a caption."""
    media = column(ids, 45, [image(ids, b["image"], frame_classes(b), b.get("alt", b["title"])),
                             heading(ids, b["caption_title"], "h3", "pes-h4 pes-accent-title pes-cap-title"),
                             text(ids, b["caption"])], content_position="center")
    steps = [icon_box(ids, "fas fa-bolt", "pes-num-step", s["title"], s["text"], position="left", title_tag="h3")
             for s in b["steps"]]
    copy = column(ids, 55, head_widgets(ids, b, center=False) + [
        widget(ids, "html", "pes-num-steps-start", html='<span class="pes-num-steps-marker"></span>')] + steps,
        "pes-num-steps", content_position="center")
    return section(ids, [media, copy], "pes-section pes-feature pes-feature-reverse", title="Steps + photo",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(100, 0, 100, 0), padding_mobile=box(70, 0, 70, 0))


def block_quotes(ids, b):
    """Review quotes (cards), warranty badges and a note."""
    cards = [column(ids, round(100 / len(b["quotes"]), 3), [widget(ids, "html", "pes-quote-widget", html=(
        f'<figure class="pes-quote"><span class="pes-quote-src">{fa_svg("fab fa-google")} '
        f'{q["source"]} <span class="pes-stars" aria-label="5 stars">★★★★★</span></span>'
        f'<blockquote>“{q["text"]}”</blockquote><figcaption>{q["name"]}</figcaption></figure>'))])
        for q in b["quotes"]]
    badges = widget(ids, "html", "pes-badges-widget", html='<div class="pes-badge-row">' + "".join(
        f'<img src="{x["url"]}" alt="{x["alt"]}" width="110" height="110"">' for x in b["badges"])
        + f'<p>{b["note"]}</p></div>')
    extra = [widget(ids, "shortcode", "pes-reviews", shortcode=b["shortcode"])] if b.get("shortcode") else []
    return section(ids, [column(ids, 100, [
        heading(ids, f'<span>{two_tone(b["title"], b.get("accent"))}</span>', "h2", "pes-title-circuit"),
        card_grid(ids, cards), badges] + extra)], "pes-section pes-quotes-section", title="Testimonials",
        padding=box(90, 0, 80, 0))


def peak_svg():
    """Illustrative peak-shaving chart: original demand vs. metered demand with a battery."""
    W, H, L, T, B, R = 560, 310, 44, 34, 262, 26
    x = lambda h: L + h / 24 * (W - L - R)
    y = lambda kw: B - kw / 200 * (B - T)
    # traced from the client's chart: original demand peaks at 200 kW around noon; the battery
    # charges overnight (~108 kW metered) and holds metered demand to 120 kW through the peak
    orig = [(0, 55), (3, 55), (4.5, 60), (6, 70), (8, 90), (10, 130), (12, 200), (14, 175), (16.2, 120),
            (18, 80), (20, 60), (22, 55), (24, 55)]
    bat = [(0, 108), (6, 108), (8, 90), (10, 120), (16.2, 120), (18, 80), (20, 60), (22, 55), (24, 55)]
    path = lambda pts: " ".join(f"{'M' if i == 0 else 'L'}{x(h):.1f} {y(k):.1f}" for i, (h, k) in enumerate(pts))
    clip = path([(9.5, 120), (10, 130), (12, 200), (14, 175), (16.2, 120)]) + " Z"
    grid = "".join(f'<line x1="{L}" x2="{W - R}" y1="{y(k):.1f}" y2="{y(k):.1f}" class="g"/>'
                   f'<text x="{L - 8}" y="{y(k) + 4:.1f}" text-anchor="end">{k}</text>' for k in (0, 50, 100, 150, 200))
    xl = "".join(f'<text x="{x(h):.1f}" y="{B + 20}" text-anchor="middle">{t}</text>'
                 for h, t in ((0, "12 AM"), (6, "6 AM"), (12, "12 PM"), (18, "6 PM"), (24, "12 AM")))
    return (f'<svg class="pes-peak-svg" viewBox="0 0 {W} {H}" role="img" aria-label="Illustrative peak shaving: '
            f'original demand peaks at 200 kW; with a battery, metered demand is held to 120 kW">'
            f'<defs><linearGradient id="pkg" x1="0" x2="1"><stop offset="0" stop-color="#dd7033"/>'
            f'<stop offset="1" stop-color="#f8da72"/></linearGradient></defs>{grid}{xl}'
            f'<text x="{L - 8}" y="{T - 18}" text-anchor="end" class="u">kW</text>'
            f'<path d="{clip}" class="shave"/>'
            f'<path d="{path(bat)}" class="bat"/><path d="{path(orig)}" class="orig"/>'
            f'<text x="{x(3):.1f}" y="{y(108) - 10:.1f}" text-anchor="middle" class="chg">Charging</text></svg>')


def block_peak_chart(ids, b):
    """Peak demand – explanation on the left, illustrative peak-shaving chart on the right."""
    copy = column(ids, 45, head_widgets(ids, b, center=False) + [
        heading(ids, b["subtitle"], "p", "pes-hero-tag")] + [
        heading(ids, b["points_title"], "h3", "pes-subhead")] + [text(ids, t) for t in b["paragraphs"]],
        content_position="center")
    chart = (f'<figure class="pes-peak"><figcaption class="pes-peak-title">{b["chart_title"]}</figcaption>'
             f'{peak_svg()}<div class="pes-peak-legend"><span class="o">Original demand</span>'
             f'<span class="b">Metered demand with battery</span></div>'
             f'<p class="pes-peak-result">{b["result"]}</p><p class="pes-peak-note">{b["result_note"]}</p></figure>')
    media = column(ids, 55, [widget(ids, "html", "pes-peak-widget", html=chart)], content_position="center")
    return section(ids, [copy, media], "pes-section pes-feature", title="Peak demand chart",
                   gap="wider", structure="20", column_position="middle",
                   padding=box(90, 0, 90, 0), padding_mobile=box(60, 0, 60, 0))


def block_cta_band(ids, b):
    """Closing band – heading, line, two buttons over a darkened photo; optional facts strip below."""
    widgets = head_widgets(ids, b) + ([] if b.get("buttons_last") else buttons(ids, b, "center"))
    if b.get("list_title"):
        widgets.append(heading(ids, b["list_title"], "p", "pes-list-title pes-center"))
    if b.get("items"):
        widgets.append(diamonds(ids, b["items"], "pes-checklist pes-center-list"
                                + (" pes-checklist-2col" if b.get("list_cols") == 2 else "")))
    if b.get("buttons_last"):
        widgets += buttons(ids, b, "center")
    if b.get("small"):
        widgets.append(heading(ids, b["small"], "p", "pes-band-small"))
    if b.get("facts"):
        widgets.append(widget(ids, "html", "pes-facts-widget", html='<div class="pes-facts">' + "".join(
            f'<div><strong>{f["title"]}</strong><span>{f["text"]}</span></div>' for f in b["facts"]) + "</div>"))
    return section(ids, [column(ids, 100, widgets)], "pes-section pes-band pes-cta-band",
                   title=b.get("label", "Closing CTA"), column_position="middle",
                   padding=box(100, 0, 70, 0), padding_mobile=box(70, 0, 50, 0),
                   **bg_image(b.get("image"), b.get("overlay", "rgba(16,16,17,0.84)")))


def block_featured_project(ids, b):
    """Featured project – heading, then a framed photo beside location, size figure, scope and status."""
    facts = [heading(ids, f'{fa_svg("fas fa-map-marker-alt")} {b["location"]}', "h3", "pes-fp-loc"),
             heading(ids, b["size"], "p", "pes-fp-size"),
             heading(ids, b["scope"], "h3", "pes-fp-scope")]
    facts += [text(ids, t) for t in b["text"]]
    if b.get("status"):
        facts.append(heading(ids, f'{fa_svg("fas fa-check-circle")} {b["status"]}', "p", "pes-fp-status"))
    photo = column(ids, 52, [image(ids, b["image"], frame_classes(b) + " pes-split-photo pes-fp-photo", b.get("alt", ""))],
                   content_position="center")
    inner = section(ids, [photo, column(ids, 48, facts, "pes-fp-facts", content_position="center")],
                    "pes-fp-row", inner=True, gap="wider", structure="20", column_position="middle")
    head = head_widgets(ids, {k: b[k] for k in ("kicker", "title", "accent") if k in b}, center=False)
    return section(ids, [column(ids, 100, head + [inner])],
                   "pes-section pes-feature pes-fp", title=b.get("label", "Featured project"),
                   padding=box(100, 0, 100, 0), padding_mobile=box(70, 0, 70, 0), **anchor(b))


PROGRESS_JS = """<script>
(function () {
  function init(box) {
    if (box.dataset.ready) return; box.dataset.ready = '1';
    var tabs = [].slice.call(box.querySelectorAll('.pes-prog-step')),
        panels = [].slice.call(box.querySelectorAll('.pes-prog-panel')),
        fill = box.querySelector('.pes-prog-fill'), of = box.querySelector('.pes-prog-of'),
        prev = box.querySelector('.pes-prog-prev'), next = box.querySelector('.pes-prog-next'),
        n = tabs.length, cur = 0;
    function show(i, focus) {
      cur = Math.max(0, Math.min(n - 1, i));
      tabs.forEach(function (t, k) {
        t.classList.toggle('is-active', k === cur); t.classList.toggle('is-done', k < cur);
        t.setAttribute('aria-selected', k === cur ? 'true' : 'false'); t.tabIndex = k === cur ? 0 : -1;
      });
      panels.forEach(function (p, k) { p.hidden = k !== cur; p.classList.toggle('is-active', k === cur); });
      fill.style.width = (n > 1 ? cur / (n - 1) * 100 : 100) + '%';
      of.textContent = 'Step ' + (cur + 1) + ' of ' + n;
      prev.disabled = cur === 0; next.disabled = cur === n - 1;
      if (focus) tabs[cur].focus();
    }
    tabs.forEach(function (t, k) {
      t.addEventListener('click', function () { show(k); });
      t.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight') { e.preventDefault(); show(cur + 1, true); }
        if (e.key === 'ArrowLeft') { e.preventDefault(); show(cur - 1, true); }
      });
    });
    prev.addEventListener('click', function () { show(cur - 1); });
    next.addEventListener('click', function () { show(cur + 1); });
    /* lightbox: steps through every photo of the project, ground to completion */
    var shots = [].slice.call(box.querySelectorAll('.pes-prog-ph button')), lb = box.querySelector('.pes-lb'),
        img = lb.querySelector('img'), cap = lb.querySelector('.pes-lb-cap'), at = 0, opener = null;
    document.body.appendChild(lb);
    function open(i) {
      at = (i + shots.length) % shots.length; var s = shots[at];
      img.src = s.dataset.full; img.alt = s.querySelector('img').alt;
      cap.innerHTML = '<span>' + s.dataset.step + '</span>' + s.dataset.cap + '<em>' + (at + 1) + ' / ' + shots.length + '</em>';
      if (lb.hidden) { opener = document.activeElement; lb.hidden = false; document.documentElement.classList.add('pes-lb-open');
        lb.querySelector('.pes-lb-close').focus(); }
      show(+s.dataset.panel);
    }
    function close() { lb.hidden = true; document.documentElement.classList.remove('pes-lb-open'); if (opener) opener.focus(); }
    shots.forEach(function (s, i) { s.addEventListener('click', function () { open(i); }); });
    lb.querySelector('.pes-lb-prev').addEventListener('click', function () { open(at - 1); });
    lb.querySelector('.pes-lb-next').addEventListener('click', function () { open(at + 1); });
    lb.querySelector('.pes-lb-close').addEventListener('click', close);
    lb.addEventListener('click', function (e) { if (e.target === lb) close(); });
    document.addEventListener('keydown', function (e) {
      if (lb.hidden) return;
      if (e.key === 'Escape') close(); if (e.key === 'ArrowRight') open(at + 1); if (e.key === 'ArrowLeft') open(at - 1);
    });
    show(0);
  }
  function run() { document.querySelectorAll('.pes-prog').forEach(init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
  window.addEventListener('elementor/frontend/init', run);
})();
</script>"""


def block_progress(ids, b):
    """Ground to completion – a numbered stepper; each step opens its photo set; photos open a lightbox."""
    uid = "pes-prog-" + ids()
    steps, panels, k = [], [], 0
    for i, st in enumerate(b["steps"]):
        num = f"{i + 1:02d}"
        last = i == len(b["steps"]) - 1
        steps.append(
            f'<button type="button" class="pes-prog-step" role="tab" id="{uid}-t{i}" aria-controls="{uid}-p{i}">'
            f'<span class="pes-prog-dot"><b>{num}</b>{fa_svg(st["icon"], "pes-prog-ico")}</span>'
            f'<span class="pes-prog-name">{st["title"]}</span>'
            f'<span class="pes-prog-count">{len(st["photos"])} photos</span></button>')
        figs = []
        for ph in st["photos"]:
            figs.append(
                f'<figure class="pes-prog-ph"><button type="button" data-full="{ph["src"]}" data-cap="{ph["cap"]}" '
                f'data-step="{num} {st["title"]}" data-panel="{i}" aria-label="Enlarge: {ph["cap"]}">'
                f'<img src="{ph["src"]}" alt="{ph["alt"]}" loading="lazy" decoding="async">'
                f'<span class="pes-prog-zoom">{fa_svg("fas fa-expand")}</span></button>'
                f'<figcaption>{ph["cap"]}</figcaption></figure>')
            k += 1
        panels.append(
            f'<div class="pes-prog-panel" role="tabpanel" id="{uid}-p{i}" aria-labelledby="{uid}-t{i}"'
            f'{"" if i == 0 else " hidden"}>'
            f'<p class="pes-prog-ptitle"><span>{num}</span>{st["title"]}</p>'
            f'<div class="pes-prog-grid pes-prog-n{len(st["photos"])}">{"".join(figs)}</div></div>')
    html = (f'<div class="pes-prog" id="{uid}">'
            f'<div class="pes-prog-track" role="tablist" aria-label="{b.get("aria", "Construction stages")}">'
            f'<span class="pes-prog-line"><span class="pes-prog-fill"></span></span>{"".join(steps)}</div>'
            f'{"".join(panels)}'
            f'<div class="pes-prog-nav"><button type="button" class="pes-prog-prev">{fa_svg("fas fa-arrow-left")} Previous step</button>'
            f'<span class="pes-prog-of">Step 1 of {len(steps)}</span>'
            f'<button type="button" class="pes-prog-next">Next step {fa_svg("fas fa-arrow-right")}</button></div>'
            f'<div class="pes-lb" role="dialog" aria-modal="true" aria-label="Project photos" hidden>'
            f'<button type="button" class="pes-lb-close" aria-label="Close">{fa_svg("fas fa-times")}</button>'
            f'<button type="button" class="pes-lb-prev" aria-label="Previous photo">{fa_svg("fas fa-chevron-left")}</button>'
            f'<figure><img src="" alt=""><figcaption class="pes-lb-cap"></figcaption></figure>'
            f'<button type="button" class="pes-lb-next" aria-label="Next photo">{fa_svg("fas fa-chevron-right")}</button>'
            f'</div></div>\n{PROGRESS_JS}')
    body = head_widgets(ids, b, center=True) + [widget(ids, "html", "pes-prog-widget", html=html)]
    return section(ids, [column(ids, 100, body)], "pes-section pes-prog-section",
                   title=b.get("label", "Ground to completion"),
                   padding=box(90, 0, 100, 0), padding_mobile=box(64, 0, 70, 0), **anchor(b))


BLOCKS = {
    "featured_project": block_featured_project,
    "progress": block_progress,
    "text_panel": block_text_panel,
    "styles": block_styles,
    "hero": block_hero,
    "feature": block_feature,
    "process": block_process,
    "intro": block_intro,
    "band": block_band,
    "benefits": block_benefits,
    "media": block_media,
    "audience": block_audience,
    "testimonials": block_testimonials,
    "faq": block_faq,
    "contact_cards": block_contact_cards,
    "why": block_why,
    "why_split": block_why_split,
    "partners": block_partners,
    "energy_tabs": block_energy_tabs,
    "service_grid": block_service_grid,
    "projects": block_projects,
    "posts": block_posts,
    "project_gallery": block_project_gallery,
    "blog_grid": block_blog_grid,
    "post_hero": block_post_hero,
    "post_body": block_post_body,
    "footer_trust": block_footer_trust,
    "footer_main": block_footer_main,
    "footer_bottom": block_footer_bottom,
    "team": block_team,
    "jobs": block_jobs,
    "licenses": block_licenses,
    "areas": block_areas,
    "form": block_form,
    "map": block_map,
    "cta": block_cta,
    "header": block_header,
    "jump": block_jump,
    "service": block_service,
    "info_cards": block_info_cards,
    "explainer": block_explainer,
    "checklist_split": block_checklist_split,
    "gallery": block_gallery,
    "hero_split": block_hero_split,
    "stats": block_stats,
    "countdown": block_countdown,
    "split": block_split,
    "lead": block_lead,
    "project_cards": block_project_cards,
    "industries": block_industries,
    "timeline": block_timeline,
    "two_lists": block_two_lists,
    "flow": block_flow,
    "steps_split": block_steps_split,
    "quotes": block_quotes,
    "peak_chart": block_peak_chart,
    "cta_band": block_cta_band,
}

STYLES_BLOCK = {"type": "styles"}
HEADER_DEFAULTS = {"type": "header", "logo": "",
                   "button": {"text": "603-340-0500", "url": "tel:+16033400500"}}


def block_name(b):
    if b["type"] == "feature":
        return f"pes-feature-{b.get('layout', 'image-right')}"
    if b["type"] == "hero" and b.get("align") == "center":
        return "pes-hero-center"
    if b["type"] == "process" and len(b["steps"]) != 3:
        return f"pes-process-{len(b['steps'])}-steps"
    return f"pes-{b['type'].replace('_', '-')}"


# ---------------------------------------------------------------------------
# Template files
# ---------------------------------------------------------------------------
def template(title, kind, content, page_settings=None):
    return {"version": TEMPLATE_VERSION, "title": title, "type": kind,
            "page_settings": page_settings or [], "content": content}


PAGE_SETTINGS = {
    "template": "elementor_header_footer",  # "Elementor Full Width": keeps the theme header/footer
    "hide_title": "yes",
    "background_background": "classic",
    "background_color": "#1B1A1A",
}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print("wrote", path.relative_to(ROOT.parent))


def build(content_path, seen_blocks):
    page = json.loads(Path(content_path).read_text())
    ids = Ids(page["slug"])
    header = page.get("header", HEADER_DEFAULTS)
    content = []
    for b in page["blocks"]:
        sec = BLOCKS[b["type"]](ids, b)
        if b.get("band"):  # darkened photo behind the section, gradient lines top and bottom
            sec["settings"].update(bg_image(b["band"], b.get("overlay", "rgba(16,16,17,0.86)")))
            sec["settings"]["css_classes"] = sec["settings"].get("css_classes", "") + " pes-band pes-band-photo"
        if b.get("bg_position"):  # e.g. "bottom center" to show the ground rather than the sky
            sec["settings"]["background_position"] = b["bg_position"]
        if b.get("divider"):
            sec["settings"]["css_classes"] = (sec["settings"].get("css_classes", "") + " pes-divider").strip()
        content.append(sec)
    # The page template holds only the page's own content: the styles live in
    # Site Settings > Custom CSS and the header is the site-wide Theme Builder header.
    kind = page.get("template_type", "page")
    settings = PAGE_SETTINGS if kind == "page" else page.get("page_settings", [])
    write_json(DIST / f"{page['slug']}.json", template(page["title"], kind, content, settings))
    # The preview shows the page as it appears on the site, header and styles included.
    before = [BLOCKS[b["type"]](ids, b) for b in page.get("preview_before", [])]
    write_preview(DIST / "preview" / f"{page['slug']}.html", page["title"],
                  [block_styles(ids), block_header(ids, header)] + before + content)

    # one standalone file per block variant (first occurrence wins)
    for b in [STYLES_BLOCK, header] + page["blocks"]:
        name = block_name(b)
        if name in seen_blocks:
            continue
        seen_blocks.add(name)
        title = "PES – " + name[4:].replace("-", " ").title()
        write_json(DIST / "blocks" / f"{name}.json",
                   template(title, "section", [BLOCKS[b["type"]](Ids("block:" + name), b)]))


# ---------------------------------------------------------------------------
# Preview: renders the same element tree with Elementor-like markup so the
# CSS can be checked in a browser without WordPress. Approximate only.
# ---------------------------------------------------------------------------
PREVIEW_MENU = ["Services", "Service O&amp;M", "Industries", "Company", "Contact Us"]
PREVIEW_MEGA = {"Services"}  # menu items with the CSS class pes-mega (three-column dropdown)
PREVIEW_SUBMENUS = {  # the site's menu: a list of names, or (group, [names]) for mega columns
    "Services": [
        ("Residential Services", ["Residential Solar", "Residential Battery Energy Storage"]),
        ("Commercial Services", ["Commercial Solar", "Utility-Scale &amp; Solar Farms",
                                 "Commercial Battery Energy Storage", "Microgrids &amp; Energy Management",
                                 "EV Charging Infrastructure", "Electrical Infrastructure"]),
        ("Projects", ["Commercial Solar", "Residential Solar", "Solar Farms", "Battery Storage",
                      "EV Infrastructure", "Electrical Infrastructure", "All Projects"]),
    ],
    "Service O&amp;M": ["Solar O&amp;M", "Battery Service", "System Troubleshooting", "Repowering",
                        "Orphaned Solar Systems"],
    "Industries": ["Commercial &amp; Industrial", "Solar Development &amp; EPCs", "Agriculture",
                   "Municipal &amp; Government", "Schools &amp; Universities",
                   "Data Centers &amp; Critical Infrastructure", "Multi-Family"],
    "Company": ["About Us", "Open Positions", "Blog"],
}
PREVIEW_ICONS = {
    "shield": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M12 2 4 5v6c0 5 3.4 9.7 8 11 4.6-1.3 8-6 8-11V5z"/></svg>',
    "award": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M12 2a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM8 16.6V22l4-2 4 2v-5.4a9 9 0 0 1-8 0z"/></svg>',
    "certificate": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="m12 1 2.6 2.3 3.4-.5.8 3.4 3 1.7-1.4 3.1 1.4 3.1-3 1.7-.8 3.4-3.4-.5L12 23l-2.6-2.3-3.4.5-.8-3.4-3-1.7L3.6 11 2.2 7.9l3-1.7.8-3.4 3.4.5z"/></svg>',
    "phone": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2 1.1.4 2.3.6 3.6.6.6 0 1 .4 1 1V20c0 .6-.4 1-1 1A17 17 0 0 1 3 4c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.3 0 .7-.2 1z"/></svg>',
    "map": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5z"/></svg>',
    "envelope": '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M2 5h20v14H2zm2 2v.5l8 5 8-5V7l-8 5z"/></svg>',
}
PREVIEW_ARTICLE = """
<p>A power outage costs a business more than lost electricity. Spoiled inventory, idle staff and missed orders add up fast. A battery energy storage system keeps critical loads running, and pairs with solar so you can keep producing even when the grid goes down.</p>
<h2>Why businesses are adding battery storage</h2>
<p>Battery systems do more than provide backup. They can lower <a href="#">demand charges</a> by covering short spikes in usage, store extra solar production for later, and give you more control over when and how you buy power.</p>
<ul><li>Backup power for critical equipment</li><li>Lower peak demand charges</li><li>More value from your solar array</li></ul>
<figure><img src="img/frame-2.jpg" alt=""><figcaption>A commercial battery installation by Porter Energy Systems.</figcaption></figure>
<h3>How to size a system</h3>
<p>The right size depends on which loads you need to protect and for how long. Our team reviews your utility data and site to recommend a system that fits your goals and budget.</p>
<blockquote>The best time to plan for an outage is before it happens.</blockquote>
<p>Ready to see what battery storage could do for your property? Book an appointment and we will walk you through the options.</p>
"""
PREVIEW_IMAGES = []
PREVIEW_SRC = {}  # element id -> stand-in image used only by the HTML preview
PREVIEW_ICON = '<svg viewBox="0 0 24 24" width="1em" height="1em"><path d="M13 2 4 14h7l-1 8 9-12h-7z"/></svg>'
PREVIEW_CALENDAR = ('<svg viewBox="0 0 448 512" width="1em" height="1em"><path d="M0 464c0 26.5 21.5 48 48 48h352'
                    'c26.5 0 48-21.5 48-48V192H0v272zm320-196c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12h-40'
                    'c-6.6 0-12-5.4-12-12v-40zm0 128c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12h-40'
                    'c-6.6 0-12-5.4-12-12v-40zM192 268c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12h-40'
                    'c-6.6 0-12-5.4-12-12v-40zm0 128c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12h-40'
                    'c-6.6 0-12-5.4-12-12v-40zM64 268c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12H76'
                    'c-6.6 0-12-5.4-12-12v-40zm0 128c0-6.6 5.4-12 12-12h40c6.6 0 12 5.4 12 12v40c0 6.6-5.4 12-12 12H76'
                    'c-6.6 0-12-5.4-12-12v-40zM400 64h-48V16c0-8.8-7.2-16-16-16h-32c-8.8 0-16 7.2-16 16v48H160V16'
                    'c0-8.8-7.2-16-16-16h-32c-8.8 0-16 7.2-16 16v48H48C21.5 64 0 85.5 0 112v48h448v-48c0-26.5-21.5-48-48-48z"/></svg>')


def render(el):
    s = el["settings"]
    if el["elType"] == "section":
        style = []
        if s.get("padding"):
            p = s["padding"]
            style.append(f"padding:{p['top']}px {p['right']}px {p['bottom']}px {p['left']}px")
        bg_url = s.get("background_image", {}).get("url")
        if not bg_url and "pes-hero" in s.get("css_classes", ""):
            bg_url = "img/hero.jpg"  # preview stand-ins only
        if not bg_url and "__dynamic__" in s:
            bg_url = "img/frame-1.jpg"  # stands in for the post's featured image
        if not bg_url and "pes-band" in s.get("css_classes", ""):
            bg_url = "img/band.jpg"
        if bg_url:
            style.append(f"background-image:url({bg_url});background-size:cover;background-position:{s.get('background_position', 'center center')}")
        overlay = ""
        if s.get("background_overlay_background") == "classic":
            overlay = f'<div class="elementor-background-overlay" style="background:{s["background_overlay_color"]}"></div>'
        elif s.get("background_overlay_background"):
            overlay = '<div class="elementor-background-overlay"></div>'
        cstyle = f"min-height:{s['custom_height']['size']}px" if s.get("height") == "min-height" else ""
        layout = "elementor-section-full_width" if s.get("layout") == "full_width" else "elementor-section-boxed"
        middle = " pv-middle" if s.get("column_position") == "middle" else ""
        kids = "".join(render(c) for c in el["elements"])
        sid = f' id="{s["_element_id"]}"' if s.get("_element_id") else ""
        return (f'<section{sid} class="elementor-section elementor-element {layout}{middle} {s.get("css_classes", "")}" '
                f'style="{";".join(style)}">{overlay}'
                f'<div class="elementor-container elementor-column-gap-{s.get("gap", "default")}" style="{cstyle}">'
                f'{kids}</div></section>')
    if el["elType"] == "column":
        center = " pv-center" if s.get("content_position") == "center" else ""
        center += " elementor-hidden-mobile" if s.get("hide_mobile") else ""
        center += " pv-half-mobile" if s.get("_inline_size_mobile") == 50 else ""
        kids = "".join(render(c) for c in el["elements"])
        bg = s.get("background_image", {}).get("url") or PREVIEW_SRC.get(el["id"])
        wrap_style = f' style="background:url({bg}) center/cover"' if bg else ""
        return (f'<div class="elementor-column elementor-element{center} {s.get("css_classes", "")}" '
                f'style="width:{s["_inline_size"]}%"><div class="elementor-widget-wrap elementor-element-populated"{wrap_style}>'
                f'{kids}</div></div>')

    kind = el["widgetType"]
    extra = ""
    if kind == "heading":
        tag = s["header_size"]
        inner = (f'<a href="{html.escape(s["link"]["url"])}">{s["title"]}</a>' if s.get("link", {}).get("url")
                 else s["title"])
        body = f'<{tag} class="elementor-heading-title">{inner}</{tag}>'
    elif kind == "text-editor":
        body = s["editor"]
    elif kind == "html":
        body = s["html"]
    elif kind == "button":
        body = (f'<div class="elementor-button-wrapper"><a class="elementor-button" href="{html.escape(s["link"]["url"])}">'
                f'<span class="elementor-button-content-wrapper"><span class="elementor-button-text">'
                f'{s["text"]}</span></span></a></div>')
    elif kind == "image":
        if "pes-logo" in s.get("_css_classes", ""):
            src = "img/logo.png"
        else:
            src = (s.get("image", {}).get("url") or PREVIEW_SRC.get(el["id"])
                   or (PREVIEW_IMAGES.pop(0) if PREVIEW_IMAGES else "img/placeholder.jpg"))
        body = f'<img src="{src}" alt="">'
    elif kind == "icon-box":
        extra = f" elementor-position-{s['position']} elementor-view-default"
        v = s["selected_icon"]["value"]
        icon_svg = next((svg for k, svg in PREVIEW_ICONS.items() if k in v),
                        PREVIEW_CALENDAR if "calendar" in v else fa_svg(v, ""))
        href = s.get("link", {}).get("url")
        ttext = f'<a href="{html.escape(href)}">{s["title_text"]}</a>' if href else f'<span>{s["title_text"]}</span>'
        title = (f'<{s["title_size"]} class="elementor-icon-box-title">{ttext}'
                 f'</{s["title_size"]}>' if s["title_text"] else "")
        body = (f'<div class="elementor-icon-box-wrapper"><div class="elementor-icon-box-icon">'
                f'<span class="elementor-icon">{icon_svg}</span></div>'
                f'<div class="elementor-icon-box-content">{title}'
                f'<p class="elementor-icon-box-description">{s["description_text"]}</p></div></div>')
    elif kind == "video":
        body = (f'<div class="elementor-wrapper elementor-open-inline" style="aspect-ratio:16/9;'
                f'background:url({PREVIEW_SRC.get(el["id"])}) center/cover;display:grid;place-items:center">'
                f'<span style="width:64px;height:64px;border-radius:50%;background:rgba(0,0,0,.55);display:grid;'
                f'place-items:center;color:#fff;font-size:26px">&#9654;</span></div>')
    elif kind == "icon-list" and any(i.get("link") for i in s["icon_list"]):
        def ic(v):
            for k in ("phone", "map", "envelope"):
                if k in v:
                    return f'<span class="elementor-icon-list-icon">{PREVIEW_ICONS[k]}</span>'
            if "clock" in v:
                return f'<span class="elementor-icon-list-icon">{PREVIEW_CALENDAR}</span>'
            return ""
        body = '<ul class="elementor-icon-list-items">' + "".join(
            f'<li class="elementor-icon-list-item"><a href="{html.escape(i["link"]["url"])}">{ic(i["selected_icon"]["value"])}'
            f'<span class="elementor-icon-list-text">{i["text"]}</span></a></li>' for i in s["icon_list"]) + "</ul>"
    elif kind == "icon-list":
        inline = " elementor-inline-items" if s.get("view") == "inline" else ""
        extra = " elementor-icon-list--layout-inline" if inline else ""
        pin = "map" in (s["icon_list"][0]["selected_icon"]["value"] if s["icon_list"] else "")
        body = f'<ul class="elementor-icon-list-items{inline}">' + "".join(
            f'<li class="elementor-icon-list-item"><span class="elementor-icon-list-icon">'
            f'{fa_svg(i["selected_icon"]["value"], "")}</span>'
            f'<span class="elementor-icon-list-text">{i["text"]}</span></li>'
            if "check" not in i["selected_icon"]["value"] and not pin else
            f'<li class="elementor-icon-list-item"><span class="elementor-icon-list-icon">'
            f'<svg viewBox="0 0 512 512" width="1em" height="1em"><path d="M173.9 439.4 7.5 273c-10-10-10-26.2 0-36.2l36.2-36.2'
            f'c10-10 26.2-10 36.2 0L192 312.7 432.1 72.6c10-10 26.2-10 36.2 0l36.2 36.2c10 10 10 26.2 0 36.2L210.1 439.4'
            f'c-10 10-26.2 10-36.2 0z"/></svg></span><span class="elementor-icon-list-text">{i["text"]}</span></li>'
            if not pin else
            f'<li class="elementor-icon-list-item"><span class="elementor-icon-list-icon">{PREVIEW_ICONS["map"]}</span>'
            f'<span class="elementor-icon-list-text">{i["text"]}</span></li>'
            for i in s["icon_list"]) + "</ul>"
    elif kind == "counter":
        body = (f'<div class="elementor-counter"><div class="elementor-counter-number-wrapper">'
                f'<span class="elementor-counter-number-prefix">{s["prefix"]}</span>'
                f'<span class="elementor-counter-number" data-to-value="{s["ending_number"]}" '
                f'data-duration="{s["duration"]}">{s["starting_number"]}</span>'
                f'<span class="elementor-counter-number-suffix">{s["suffix"]}</span></div></div>')
    elif kind == "accordion":
        body = '<div class="elementor-accordion">' + "".join(
            f'<div class="elementor-accordion-item"><div class="elementor-tab-title{" elementor-active" if n == 0 else ""}">'
            f'<span class="elementor-accordion-icon elementor-accordion-icon-left">'
            f'<span class="elementor-accordion-icon-{"opened" if n == 0 else "closed"}">{"&minus;" if n == 0 else "+"}</span></span>'
            f'<a class="elementor-accordion-title" href="#">{t["tab_title"]}</a></div>'
            f'<div class="elementor-tab-content" style="display:{"block" if n == 0 else "none"}">{t["tab_content"]}</div></div>'
            for n, t in enumerate(s["tabs"])) + "</div>"
    elif kind == "social-icons":
        body = '<div class="elementor-social-icons-wrapper elementor-grid">' + "".join(
            f'<span class="elementor-grid-item"><a class="elementor-icon elementor-social-icon" href="#">'
            f'<span class="pv-soc">{next((v for k, v in {"facebook": "f", "instagram": "ig", "linkedin": "in", "youtube": "▶"}.items() if k in x["social_icon"]["value"]), "•")}</span></a></span>'
            for x in s["social_icon_list"]) + "</div>"
    elif kind == "theme-post-title":
        body = f'<h1 class="elementor-heading-title">How Battery Storage Keeps Your Business Running Through Outages</h1>'
    elif kind == "post-info":
        if s["icon_list"][0]["type"] == "terms":
            body = '<ul class="elementor-inline-items elementor-icon-list-items elementor-post-info"><li class="elementor-icon-list-item"><span class="elementor-icon-list-text elementor-post-info__item"><span class="elementor-post-info__terms-list"><a class="elementor-post-info__terms-list-item" href="#">Battery Storage</a></span></span></li></ul>'
        else:
            body = ('<ul class="elementor-inline-items elementor-icon-list-items elementor-post-info">'
                    f'<li class="elementor-icon-list-item"><span class="elementor-icon-list-icon">{PREVIEW_CALENDAR}</span><span class="elementor-icon-list-text">October 22, 2026</span></li>'
                    '<li class="elementor-icon-list-item"><span class="elementor-icon-list-text">Porter Energy Systems</span></li></ul>')
    elif kind == "theme-post-content":
        body = PREVIEW_ARTICLE
    elif kind == "share-buttons":
        body = '<div class="elementor-grid">' + "".join(
            f'<div class="elementor-grid-item"><div class="elementor-share-btn elementor-share-btn_{n}"><span class="elementor-share-btn__icon">{l}</span></div></div>'
            for n, l in [("facebook", "f"), ("linkedin", "in"), ("twitter", "X"), ("email", "@")]) + "</div>"
    elif kind == "post-navigation":
        body = ('<div class="elementor-post-navigation"><div class="elementor-post-navigation__prev elementor-post-navigation__link"><a href="#">'
                '<span class="post-navigation__arrow-wrapper post-navigation__arrow-prev">&#8249;</span><span class="elementor-post-navigation__link__prev">'
                '<span class="post-navigation__prev--label">Previous Post</span><span class="post-navigation__prev--title">5 Signs Your Solar System Needs Service</span></span></a></div>'
                '<div class="elementor-post-navigation__next elementor-post-navigation__link"><a href="#"><span class="elementor-post-navigation__link__next">'
                '<span class="post-navigation__next--label">Next Post</span><span class="post-navigation__next--title">EV Charging For Your Workplace</span></span>'
                '<span class="post-navigation__arrow-wrapper post-navigation__arrow-next">&#8250;</span></a></div></div>')
    elif kind == "image-gallery":
        pics = [p["url"] for p in s.get("wp_gallery", [])] or PREVIEW_SRC.get(el["id"]) or ["img/placeholder.jpg"]
        body = '<div class="gallery">' + "".join(
            f'<figure class="gallery-item"><div class="gallery-icon"><a href="{u}" data-elementor-open-lightbox="yes">'
            f'<img src="{u}" alt=""></a></div></figure>' for u in pics) + '</div>'
    elif kind == "toggle":
        t = s["tabs"][0]
        body = (f'<div class="elementor-toggle"><div class="elementor-toggle-item">'
                f'<div class="elementor-tab-title" onclick="this.classList.toggle(\'elementor-active\');'
                f'this.nextElementSibling.style.display=this.classList.contains(\'elementor-active\')?\'block\':\'none\'">'
                f'<span class="elementor-toggle-icon elementor-toggle-icon-right"><span class="elementor-toggle-icon-closed">&#9662;</span></span>'
                f'<a class="elementor-toggle-title" href="#" onclick="return false">{t["tab_title"]}</a></div>'
                f'<div class="elementor-tab-content" style="display:none">{t["tab_content"]}</div></div></div>')
    elif kind == "image-carousel":
        n = PREVIEW_SRC.get(el["id"], 8) if isinstance(PREVIEW_SRC.get(el["id"]), int) else 8
        logo = ('<div class="pv-logo">PARTNER {k}</div>')
        items = "".join(logo.format(k=k % n + 1) for k in range(n * 2))
        body = f'<div class="pv-marquee"><div class="pv-marquee-track">{items}</div></div>'
    elif kind == "posts" and s.get("classic_thumbnail") == "left":
        body = '<div class="elementor-posts-container elementor-posts pv-side">' + "".join(
            f'<article class="elementor-post elementor-posts--thumbnail-left"><a class="elementor-post__thumbnail__link" href="#">'
            f'<div class="elementor-post__thumbnail"><img src="img/frame-{k}.jpg" alt=""></div></a><div class="elementor-post__text">'
            f'<h4 class="elementor-post__title"><a href="#">{t}</a></h4><div class="elementor-post__meta-data">'
            f'<span class="elementor-post-date">October {k + 10}, 2026</span></div></div></article>'
            for k, t in [(1, "5 Signs Your Solar System Needs Service"), (2, "Is Battery Backup Worth It In NH?"),
                         (3, "EV Charging For Your Workplace"), (1, "What Repowering Means For Older Arrays")]) + "</div>"
    elif kind == "posts":
        n = s.get("classic_posts_per_page", 3)
        pages = ('<nav class="elementor-pagination"><span class="page-numbers prev">« Previous</span>'
                 '<span class="page-numbers current">1</span><a class="page-numbers" href="#">2</a>'
                 '<a class="page-numbers" href="#">3</a><a class="page-numbers next" href="#">Next »</a></nav>'
                 if s.get("pagination_type") else "")
        cards = "".join(
            f'<article class="elementor-post"><a class="elementor-post__thumbnail__link" href="#"><div class="elementor-post__thumbnail">'
            f'<img src="img/frame-{k}.jpg" alt=""></div></a><div class="elementor-post__text">'
            f'<h3 class="elementor-post__title"><a href="#">Blog post title number {k} goes here</a></h3>'
            f'<div class="elementor-post__meta-data"><span class="elementor-post-date">October {k}, 2026</span></div>'
            f'<div class="elementor-post__excerpt"><p>The first lines of the post appear here automatically as a short excerpt…</p></div>'
            f'<a class="elementor-post__read-more" href="#">Read More</a></div></article>' for k in [1, 2, 3] * (n // 3))
        body = f'<div class="elementor-posts-container elementor-posts elementor-grid">{cards}</div>{pages}'
    elif kind == "flip-box":
        src = s.get("image", {}).get("url") or PREVIEW_SRC.get(el["id"], "")
        btn = (f'<a class="elementor-flip-box__button elementor-button" href="#">{s["button_text"]}</a>'
               if s.get("button_text") else "")
        body = ('<div class="elementor-flip-box" tabindex="0">'
                '<div class="elementor-flip-box__layer elementor-flip-box__front"><div class="elementor-flip-box__layer__overlay">'
                f'<div class="elementor-flip-box__layer__inner"><div class="elementor-flip-box__image"><img src="{src}" alt=""></div>'
                f'<h3 class="elementor-flip-box__layer__title">{s["title_text_a"]}</h3>'
                f'<div class="elementor-flip-box__layer__description">{s["description_text_a"]}</div></div></div></div>'
                '<div class="elementor-flip-box__layer elementor-flip-box__back"><div class="elementor-flip-box__layer__overlay">'
                f'<div class="elementor-flip-box__layer__inner"><h3 class="elementor-flip-box__layer__title">{s["title_text_b"]}</h3>'
                f'<div class="elementor-flip-box__layer__description">{s["description_text_b"]}</div>{btn}</div></div></div></div>')
        extra = " elementor-flip-box--effect-flip elementor-flip-box--direction-left"
    elif kind == "google_maps":
        q = html.escape(s["address"])
        body = (f'<div class="elementor-custom-embed"><div style="height:{s["height"]["size"]}px;display:grid;place-items:center;'
                f'background:#2b2b2d;color:#bbb;font:15px sans-serif;text-align:center">Google Map<br>{q}</div></div>')
    elif kind == "shortcode":
        body = (f'<div class="elementor-shortcode"><div style="padding:40px;text-align:center;color:#999;'
                f'border:1px dashed #555">Google reviews from {html.escape(s["shortcode"])} appear here</div></div>')
    elif kind == "nav-menu":
        extra = " elementor-nav-menu--dropdown-tablet elementor-nav-menu__text-align-aside elementor-nav-menu--toggle elementor-nav-menu--burger"
        arrow = '<span class="sub-arrow"><i class="pv-chev"></i></span>'

        def sub_list(subs):
            lis = ""
            for x in subs:
                if isinstance(x, tuple):
                    lis += (f'<li class="menu-item menu-item-has-children"><a href="#" class="elementor-sub-item has-submenu">'
                            f'{x[0]}{arrow}</a>{sub_list(x[1])}</li>')
                else:
                    lis += f'<li class="menu-item"><a href="#" class="elementor-sub-item">{x}</a></li>'
            return f'<ul class="sub-menu elementor-nav-menu--dropdown">{lis}</ul>'

        def items(sub_class):
            out = ""
            for name in PREVIEW_MENU:
                subs = PREVIEW_SUBMENUS.get(name)
                link = f'<a href="#" class="elementor-item{" has-submenu" if subs else ""}">{name}{arrow if subs else ""}</a>'
                cls = " menu-item-has-children" if subs else ""
                cls += " pes-mega" if name in PREVIEW_MEGA else ""
                out += f'<li class="menu-item{cls}">{link}{sub_list(subs) if subs else ""}</li>'
            return out
        body = ('<nav class="elementor-nav-menu--main elementor-nav-menu__container elementor-nav-menu--layout-horizontal e--pointer-none">'
                f'<ul class="elementor-nav-menu">{items("")}</ul></nav>'
                '<div class="elementor-menu-toggle" role="button" tabindex="0" aria-label="Menu" '
                'onclick="this.classList.toggle(\'elementor-active\')"><span class="pv-burger">&#9776;</span></div>'
                '<nav class="elementor-nav-menu--dropdown elementor-nav-menu__container">'
                f'<ul class="elementor-nav-menu">{items("sub")}</ul></nav>')
    elif kind == "wp-widget-nav_menu":
        items = ["Solution", "Service O&amp;M", "Projects", "Company", "Contact Us", "Industry"]
        body = '<ul class="menu">' + "".join(
            f'<li class="menu-item menu-item-has-children"><a href="#">{i}</a></li>' for i in items) + "</ul>"
    else:
        body = ""
    return (f'<div class="elementor-element elementor-widget elementor-widget-{kind}{extra} {s.get("_css_classes", "")}">'
            f'<div class="elementor-widget-container">{body}</div></div>')


# Minimal stand-in for Elementor's own frontend CSS.
PREVIEW_BASE_CSS = """
*{box-sizing:border-box} body{margin:0;background:#fff;font-family:sans-serif}
.elementor-section{position:relative}
.elementor-background-overlay{position:absolute;inset:0;background:linear-gradient(90deg,rgba(0,0,0,.78),rgba(0,0,0,.05) 80%)}
.elementor-container{display:flex;margin:0 auto;position:relative}
.elementor-section-boxed>.elementor-container{max-width:1140px}
.pv-middle>.elementor-container{align-items:center}
.elementor-column{display:flex;min-height:1px;position:relative}
.elementor-widget-wrap{display:flex;flex-wrap:wrap;align-content:flex-start;width:100%;position:relative}
.pv-center>.elementor-widget-wrap{align-content:center}
.elementor-column-gap-default>.elementor-column>.elementor-element-populated{padding:10px}
.elementor-column-gap-extended>.elementor-column>.elementor-element-populated{padding:15px}
.elementor-column-gap-wider>.elementor-column>.elementor-element-populated{padding:30px}
.elementor-widget-wrap>.elementor-element{width:100%}
.elementor-widget:not(:last-child){margin-bottom:20px}
.elementor-heading-title{margin:0;padding:0;line-height:1}
.elementor-widget-container p{margin:0 0 1em}
.elementor-button{display:inline-block;text-decoration:none}
.elementor-widget-image{text-align:center}
.elementor-widget-image img{max-width:100%;height:auto;vertical-align:middle}
.elementor-icon{display:inline-block;line-height:1;font-size:50px}
.elementor-icon svg{width:1em;height:1em;display:block}
.elementor-widget-icon-box .elementor-icon-box-wrapper{text-align:center}
.elementor-icon-box-title{margin:0}
.elementor-icon-box-description{margin:0}
.elementor-icon-list-items{list-style:none;margin:0;padding:0}
.elementor-icon-list-item{display:flex;align-items:center}
.elementor-flip-box{position:relative;height:480px;perspective:1000px}
.elementor-flip-box__layer{position:absolute;inset:0;transition:transform .6s;backface-visibility:hidden;transform-style:preserve-3d}
.elementor-flip-box__layer__overlay{display:flex;height:100%;align-items:center;justify-content:center;text-align:center}
.elementor-flip-box__back{transform:rotateY(180deg)}
.elementor-flip-box:hover .elementor-flip-box__front{transform:rotateY(-180deg)}
.elementor-flip-box:hover .elementor-flip-box__back{transform:none}
.elementor-inline-items{display:flex;flex-wrap:wrap}
.pv-marquee{overflow:hidden}.pv-marquee-track{display:flex;gap:48px;width:max-content;animation:pvm 30s linear infinite}
.pv-logo{width:150px;height:70px;display:grid;place-items:center;border:1px dashed #666;color:#999;font:600 13px sans-serif}
@keyframes pvm{to{transform:translateX(-50%)}}
.elementor-posts{display:grid;grid-template-columns:repeat(3,1fr);gap:30px}
.elementor-posts.pv-side{grid-template-columns:1fr;gap:16px}
.elementor-posts--thumbnail-left{display:flex;gap:14px}.elementor-posts--thumbnail-left .elementor-post__thumbnail__link{width:34%;flex:none}
.elementor-post-navigation{display:flex;justify-content:space-between}.elementor-post-navigation a{display:flex;align-items:center;gap:10px;text-decoration:none}
.elementor-post-navigation__link__prev,.elementor-post-navigation__link__next{display:flex;flex-direction:column}
.elementor-share-btn{display:grid;place-items:center;width:42px;height:42px}
.pes-share .elementor-grid{display:flex;gap:10px}
.elementor-post__thumbnail img{width:100%;display:block}
.elementor-widget-wrap>.elementor-element.pes-btn-inline{width:auto}
@media(max-width:767px){.elementor-posts{grid-template-columns:1fr}}
.elementor-column-gap-narrow>.elementor-column>.elementor-element-populated{padding:5px}
.pes-logo img{height:44px;width:auto}
.elementor-nav-menu{display:flex;flex-wrap:wrap;list-style:none;margin:0;padding:0}
.elementor-nav-menu li{position:relative}
.elementor-nav-menu--main .sub-menu{display:none;position:absolute;top:100%;left:0;list-style:none;margin:0;padding:0;min-width:220px;z-index:60}
.elementor-nav-menu--main li:hover>.sub-menu{display:block}
.elementor-nav-menu a{display:flex;align-items:center}
.pv-chev{display:inline-block;width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(45deg);margin:0 0 3px}
.elementor-menu-toggle{display:none;cursor:pointer}
.elementor-nav-menu--dropdown.elementor-nav-menu__container{display:none}

@media(max-width:1024px){
 .elementor-nav-menu--dropdown-tablet .elementor-nav-menu--main{display:none}
 .elementor-nav-menu--dropdown-tablet .elementor-menu-toggle{display:flex}
 .elementor-menu-toggle.elementor-active+.elementor-nav-menu__container{display:block}
 .elementor-nav-menu--dropdown .elementor-nav-menu{flex-direction:column;flex-wrap:nowrap}
 .elementor-nav-menu--dropdown .sub-menu{list-style:none;margin:0;padding:0}
}
@media(max-width:767px){
}
@media(max-width:767px){.elementor-container{flex-wrap:wrap}.elementor-column{width:100%!important}
.elementor-column.pv-half-mobile{width:50%!important}.elementor-hidden-mobile{display:none!important}}
"""


PREVIEW_JS = """<script>/* preview only: Elementor animates its Counter widget the same way */
(function () {
  var els = document.querySelectorAll('.elementor-counter-number[data-to-value]');
  if (!els.length) return;
  function run(el) {
    var to = +el.dataset.toValue, dur = +el.dataset.duration || 2000, t0 = null;
    function step(t) { t0 = t0 || t; var k = Math.min(1, (t - t0) / dur);
      el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(step); }
    requestAnimationFrame(step);
  }
  var io = new IntersectionObserver(function (es) { es.forEach(function (e) {
    if (e.isIntersecting) { run(e.target); io.unobserve(e.target); } }); }, {threshold: 0.4});
  els.forEach(function (el) { io.observe(el); });
})();
</script>"""


def write_preview(path, title, sections):
    path.parent.mkdir(parents=True, exist_ok=True)
    preview_dir = ROOT / "dist" / "preview" / "img"
    PREVIEW_IMAGES[:] = sorted(f"img/{p.name}" for p in preview_dir.glob("frame-*.jpg")) if preview_dir.exists() else []
    body = "".join(render(s) for s in sections)

    def embed(m):  # inline every preview image so the file works on its own, anywhere
        f = preview_dir / m.group(2)
        if not f.exists():
            return m.group(0)
        mime = "image/png" if f.suffix == ".png" else "image/jpeg"
        return f"{m.group(1)}data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}"
    body = re.sub(r'(src="|url\()img/([\w.-]+)', embed, body)
    path.write_text(
        f"<!doctype html><html><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(re.sub('<[^>]+>', ' ', title))} – preview</title>"
        f"<style>{PREVIEW_BASE_CSS}</style></head>"
        f"<body><div class='elementor elementor-preview'>{body}</div>{PREVIEW_JS}</body></html>\n")
    print("wrote", path.relative_to(ROOT.parent))


# Templates whose styles are only needed on their own page(s). Their rules go into a
# page-level stylesheet (Page Settings > Advanced > Custom CSS) instead of Site Settings.
PAGE_CSS_GROUPS = {
    "pes-home": "home",
    "pes-contact-us": "contact",
    "pes-about-us": "about", "pes-open-positions": "about",
    "pes-projects": "projects",
    "pes-blog": "blog", "pes-single-post": "blog",
    "pes-service-maintenance": "service",
    "pes-commercial-solar": "service", "pes-residential-solar": "service",
    "pes-commercial-battery-energy-storage": "service", "pes-electrical-infrastructure": "service",
    "pes-utility-scale-solar-farms": "service",
}
PAGE_CSS_WHERE = {
    "home": "the Home page",
    "contact": "the Contact Us page",
    "about": "the About Us page AND the Open Positions page",
    "projects": "the Projects page",
    "blog": "the Blog page AND the Single Post template (Theme Builder)",
    "service": ("the Service & Maintenance page AND each service page (Commercial & Industrial Solar, "
                "Utility-Scale Solar, Commercial Battery Storage & Microgrids, Residential Solar & Battery "
                "Storage, Electrical Infrastructure)"),
}
HEADER_ONLY = {"pes-header", "pes-header-cta", "pes-header-styles", "pes-logo", "pes-mega", "pes-nav", "pes-nav-col"}


def css_rules(text):
    """Split CSS into top-level chunks: (prelude, body) pairs."""
    out, depth, start = [], 0, 0
    for j, ch in enumerate(text):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                chunk = text[start:j + 1].strip()
                out.append((chunk[:chunk.index("{")].strip(), chunk[chunk.index("{") + 1:-1].strip()))
                start = j + 1
    return out


def class_usage():
    """pes- class -> set of stylesheet groups ("site" or a page group) that use it."""
    use = {}
    files = list(DIST.glob("pes-*.json")) + [DIST / "blocks" / "pes-header.json"]
    for f in files:
        group = PAGE_CSS_GROUPS.get(f.stem, "site")
        for c in set(re.findall(r"\bpes-[a-z0-9-]+", f.read_text())):
            use.setdefault(c, set()).add(group)
    return use


# kept in the site stylesheet even if only one page uses them now, so it needn't be re-pasted
PIN_SITE = {"pes-card-note"}
PIN_SITE_SELECTORS = {".elementor .pes-feature .pes-body + .pes-why-row",
                      ".elementor .pes-hero-center .pes-btn-inline",
                      ".elementor .pes-hero-center .elementor-widget-wrap:has(> .pes-btn-inline)"}


def rule_dest(selector, use):
    """Where a rule belongs: "site", a page group, or None (header-only / unused)."""
    classes = set(re.findall(r"\.(pes-[a-z0-9-]+)", selector))
    if (m := re.match(r"\s*@keyframes\s+(pes-[a-z0-9-]+)", selector)) and m.group(1) in use:
        classes = {m.group(1)}  # a keyframes block goes with the component of the same name
    if not classes:
        return None if "elementor-location-header" in selector else ["site"]
    if classes <= HEADER_ONLY:
        return None  # the header template carries its own copy
    if classes & PIN_SITE or selector.strip() in PIN_SITE_SELECTORS:
        return ["site"]
    groups = set().union(*(use.get(c, set()) for c in classes - HEADER_ONLY))
    if not groups:
        return None  # class no longer used by any template
    if len(groups) == 1:
        return [groups.pop()]
    # e.g. ".pes-cta-band .pes-btn-inline": only applies where every class appears together
    common = set.intersection(*(use.get(c, set()) for c in classes - HEADER_ONLY))
    if len(classes) > 1 and len(common) == 1 and common <= {"about", "projects"} and "service" in groups:
        return sorted(common)  # e.g. ".pes-photos-2 .pes-proj-gallery": only the Projects page has both
    if len(classes) > 1 and "service" in common and "site" not in common and len(common) <= 2:
        return sorted(common)  # a descendant rule only applies where all its classes meet
    # shared by the service pages and one other page -> a copy in each page file, so reusing a
    # Home/Contact component on the service pages doesn't change the site-wide stylesheet
    if "service" in groups and len(groups) == 2 and "site" not in groups:
        return sorted(groups)
    return ["site"]


def format_rules(rules, indent=""):
    lines = []
    for sel, body in rules:
        decls = [d.strip() for d in re.split(r";(?![^(]*\))", body) if d.strip()]
        one = f"{indent}{sel} {{ {'; '.join(decls)}; }}"
        lines.append(one if len(one) <= 140 else
                     f"{indent}{sel} {{\n" + "".join(f"{indent}  {d};\n" for d in decls) + f"{indent}}}")
    return "\n".join(lines)


def write_site_css():
    """dist/pes-site.css – the stylesheet for Elementor > Site Settings > Custom CSS – plus
    dist/page-css/*.css for page-only styles. Header rules are left out (the header template
    carries its own) and so are rules for classes no template uses any more.
    Elementor puts its own styles first in Site Settings, so an @import there would be
    ignored; the fonts are loaded by setting them as Global Fonts instead."""
    css = re.sub(r"/\*.*?\*/", "", CSS_FILE.read_text(), flags=re.S)
    css = re.sub(r"@import url\([^)]*\);", "", css)
    use = class_usage()
    out = {}  # dest -> list of (media or None, [rules])
    dropped = 0

    def add(dest, media, rule):
        blocks = out.setdefault(dest, [])
        if blocks and blocks[-1][0] == media:
            blocks[-1][1].append(rule)
        else:
            blocks.append((media, [rule]))

    for sel, body in css_rules(css):
        if sel.startswith("@media"):
            for isel, ibody in css_rules(body):
                d = rule_dest(isel, use)
                for dest in d or []:
                    add(dest, sel, (isel, ibody))
                if not d:
                    dropped += 1
        else:
            d = rule_dest(sel, use)
            for dest in d or []:
                add(dest, None, (sel, body))
            if not d:
                dropped += 1

    def render(blocks):
        parts = []
        for media, rules in blocks:
            parts.append(format_rules(rules) if media is None else
                         f"{media} {{\n{format_rules(rules, '  ')}\n}}")
        return "\n".join(parts) + "\n"

    site = ("/* PES site-wide styles – replace EVERYTHING in Elementor > Site Settings > Custom CSS with this.\n"
            "   Page-only styles are in dist/page-css/. Fonts load from Site Settings > Global Fonts. */\n"
            + render(out.pop("site")))
    for name in ("pes-site.css", "pes-site.min.css", "pes-site-FULL-REPLACE.css"):
        (DIST / name).write_text(site)
    print("wrote", (DIST / "pes-site.css").relative_to(ROOT.parent), f"({len(site) // 1024} KB, {dropped} rules dropped)")

    page_dir = DIST / "page-css"
    page_dir.mkdir(exist_ok=True)
    for old in page_dir.glob("*.css"):
        old.unlink()
    for group, blocks in sorted(out.items()):
        text = (f"/* PES {group} styles – paste into Page Settings (gear icon) > Advanced > Custom CSS on\n"
                f"   {PAGE_CSS_WHERE[group]}. */\n" + render(blocks))
        (page_dir / f"pes-{group}.css").write_text(text)
        print("wrote", (page_dir / f"pes-{group}.css").relative_to(ROOT.parent), f"({len(text) // 1024} KB)")


def main(argv):
    # content/pages/ (generated from the copy doc) last, so the standalone blocks come from the templates
    files = argv[1:] or [str(p) for d in ("", "pages") for p in sorted((ROOT / "content" / d).glob("*.json"))]
    seen = set()
    for f in files:
        build(f, seen)
    write_site_css()


if __name__ == "__main__":
    main(sys.argv)
