"""Turn the 20-page website copy Word doc into Service / Industry page content files.

Usage: python3 build_pages.py <copy.docx>
Writes elementor/content/pages/<slug>.json; then run scripts/build.py to make the templates.

The layout and wording patterns follow the live Agriculture page (built by hand), so
Agriculture itself is skipped.
"""
import json
import re
import sys
from pathlib import Path

from parse_docx import parse

OUT = Path(__file__).resolve().parent.parent / "content" / "pages"
BOOK = "/contact-us/#book-appointment"
SKIP = {"Agriculture"}

# Shared copy, as edited on the Agriculture page
BAND_TEXT = "We evaluate the underlying operating and electrical conditions before recommending equipment or a project scope."
PROCESS_SUB = "Our work starts with the site conditions and ends with verified results and a clear support plan."
CTA_TEXT = ("Share your site, goals and current challenges. We will help identify the next practical step "
            "and the information needed to evaluate it.")
UPLOADS = "https://1289595.us25.myftpupload.com/wp-content/uploads/2026/10/"
HERO_VIDEO = UPLOADS + "Porter-Electrical-Team-Video.mp4"
SECTION_BG = UPLOADS + "qtq80-45vu5l.jpeg"  # band, process and reviews backgrounds
STEP_ICONS = ["fas fa-file-invoice-dollar", "fas fa-solar-panel", "far fa-handshake", "far fa-calendar-alt"]

# name: (slug, intro title, intro accent, topic, "for your …", band kicker, H1 split, problem split)
# "|" marks where the white heading ends and the gradient part begins.
PAGES = {
    "Commercial Solar": ("commercial-solar", "What Is", "Commercial Solar", "Commercial Solar", "Business", None,
                         "Turn Your Roof Into a|Long-Term Business Advantage.",
                         "Every dollar spent on avoidable electricity costs|is a dollar unavailable for growth."),
    "Commercial Battery Energy Storage": (
        "commercial-battery-energy-storage", "What Is Commercial", "Battery Energy Storage",
        "Commercial Battery Energy Storage", "Facility", None,
        "Store More Power.|Take Back More Control.",
        "Peak demand can drive outsized costs,|while grid disruptions can expose operational vulnerabilities."),
    "Electrical Infrastructure": (
        "electrical-infrastructure", "What Is", "Electrical Infrastructure", "Electrical Infrastructure",
        "Facility", None,
        "Your Energy Strategy Is Only as Strong as|Its Electrical Foundation.",
        "Outdated electrical infrastructure can hold back|every energy investment you want to make."),
    "EV Charging Infrastructure": (
        "ev-charging-infrastructure", "What Is", "EV Charging Infrastructure", "EV Charging Infrastructure",
        "Property", None,
        "Get Your Property Ready for|What Drives Next.",
        "Poorly planned charging can strain capacity,|frustrate drivers, and make future expansion expensive."),
    "Microgrids & Energy Management": (
        "microgrids-energy-management", "What Are", "Microgrids & Energy Management",
        "Microgrids & Energy Management", "Facility", None,
        "Stop Managing Energy Assets|in Isolation.",
        "Disconnected energy equipment can leave|savings and resilience opportunities on the table."),
    "Residential Battery Energy Storage": (
        "residential-battery-energy-storage", "What Is Residential", "Battery Energy Storage",
        "Residential Battery Energy Storage", "Home", None,
        "When the Grid Goes Down,|Your Home Should Have a Plan.",
        "A power outage can disrupt the parts of home life|you depend on most."),
    "Residential Solar": (
        "residential-solar", "What Is", "Residential Solar", "Residential Solar", "Home", None,
        "Put Your Roof to Work|for Your Home.",
        "Rising electricity costs can keep taking|a bigger share of the household budget."),
    "Utility-Scale & Solar Farms": (
        "utility-scale-solar-farms", "What Is", "Utility-Scale Solar", "Utility-Scale & Solar Farms",
        "Project", None,
        "Large-Scale Solar Demands More Than|Installation Capacity.",
        "On large solar projects, electrical execution problems|can ripple through the entire schedule."),
    "Battery Service": (
        "battery-service", "What Is", "Battery Service", "Battery Service", "System", None,
        "A Battery System Is Only Valuable|When It Performs.",
        "Undetected battery faults can turn a valuable asset|into an operational liability."),
    "Orphaned Solar Systems": (
        "orphaned-solar-systems", "What Are", "Orphaned Solar Systems", "Orphaned Solar System Support",
        "System", "Why Orphaned System Support Matters",
        "Your Solar Installer Disappeared.|Your Investment Did Not.",
        "A missing installer should not leave a working energy investment|without a future."),
    "Repowering": (
        "repowering", "What Is", "Solar Repowering", "Solar Repowering", "System", None,
        "Your Solar System Has More Potential Than|Its Aging Equipment.",
        "Aging equipment can quietly drain value|from a solar asset year after year."),
    "Solar O&M": (
        "solar-om", "What Is", "Solar O&M", "Solar O&M", "System", None,
        "Installation Is the Beginning.|Performance Is the Goal.",
        "A solar system that is not performing|is an investment that is not delivering."),
    "System Troubleshooting": (
        "system-troubleshooting", "What Is", "System Troubleshooting", "System Troubleshooting", "System", None,
        "When Energy Production Drops,|Guesswork Gets Expensive.",
        "Every day of unexplained underperformance can mean|lost production and mounting uncertainty."),
    "Commercial & Industrial": (
        "commercial-industrial", "What Is Commercial & Industrial", "Energy Management",
        "Commercial & Industrial Energy Management", "Business",
        "Why Energy Management Matters For Businesses",
        "Energy Costs Should Not Control|Your Competitive Edge.",
        "Unpredictable energy expenses can undermine margins|across an entire operation."),
    "Data Centers & Critical Infrastructure": (
        "data-centers-critical-infrastructure", "What Is Critical Infrastructure", "Energy Management",
        "Critical Infrastructure Energy Management", "Facility",
        "Why Energy Management Matters For Critical Facilities",
        "For Critical Operations,|Power Is Not Optional.",
        "For critical facilities, even brief power problems|can carry serious consequences."),
    "Multi-Family": (
        "multi-family", "What Is Multi-Family", "Energy Management", "Multi-Family Energy Management",
        "Property", "Why Energy Management Matters For Multi-Family Properties",
        "Make Energy Infrastructure a|Property Advantage.",
        "A property that cannot keep pace with energy expectations|risks falling behind."),
    "Municipal & Government": (
        "municipal-government", "What Is Municipal", "Energy Management", "Municipal Energy Management",
        "Community", "Why Energy Management Matters For Communities",
        "Public Budgets Are Tight.|Energy Infrastructure Should Work Harder.",
        "Every avoidable energy expense|competes with essential public priorities."),
    "Schools & Universities": (
        "schools-universities", "What Is Campus", "Energy Management", "Campus Energy Management",
        "Campus", "Why Energy Management Matters For Schools",
        "Invest More in Education.|Waste Less on Energy.",
        "Money lost to inefficient energy infrastructure|is money unavailable for education."),
    "Solar Development & EPCs": (
        "solar-development-epcs", "What Is Solar Development", "Electrical Support",
        "Solar Development & EPC Electrical Support", "Project",
        "Why Electrical Execution Matters For Solar Projects",
        "Your Project Schedule Needs an Electrical Partner|You Can Count On.",
        "When electrical work slips,|the entire project feels the impact."),
}
RESIDENTIAL = {"Residential Solar", "Residential Battery Energy Storage"}
LARGER = {"Utility-Scale & Solar Farms": "project", "Solar Development & EPCs": "project"}
Q1 = {"Utility-Scale & Solar Farms": "What does a utility-scale solar project involve?"}


def split(s):
    a, b = s.split("|")
    return a.strip(), b.strip()


def lower(s):
    """Sentence-case a topic but keep acronyms (EV, O&M, EPC)."""
    return " ".join(w if re.fullmatch(r"[A-Z&]{2,}s?", w) else w.lower() for w in s.split())


def after_colon(s):
    return s.split(":", 1)[1].strip()


def build_page(p):
    name = p["name"]
    slug, i_title, i_accent, topic, fit, band_kicker, h1, problem = PAGES[name]
    s = p["sections"]
    hero_title, hero_sub, hero_cta = s[1]["body"][0], s[1]["body"][1], after_colon(s[1]["body"][2])
    cta = {"text": hero_cta, "url": BOOK}
    h1_a, h1_b = split(h1)
    pb_a, pb_b = split(problem)
    video_text = re.split(r"\s*Video production note:", s[6]["body"][0])[0].strip()
    faqs = [{"q": q, "a": a} for q, a in s[9]["subs"]]
    faqs[0]["q"] = Q1.get(name, f"What does {lower(topic)} involve?")
    faqs[1]["q"] = ("Do you also handle larger commercial projects?" if name in RESIDENTIAL
                    else f"Can this be designed for a larger {LARGER.get(name, 'facility')}?")
    assert len(faqs) == 5 and len(s[4]["items"]) == 5 and len(s[7]["subs"]) == 5, name
    blocks = [
        {"type": "hero", "align": "center", "title": hero_title, "text": hero_sub,
         "button": dict(cta, style="pes-btn-solid pes-align-center"), "image": "", "video": HERO_VIDEO},
        {"type": "intro", "kicker": name, "title": i_title, "accent": i_accent, "text": s[2]["body"][0],
         "points_title": f"Common Misconceptions of {topic}",
         "points": [{"title": t, "text": f"This isn’t true. {a}"} for t, a in s[2]["subs"]],
         "media": "image", "image": "", "button": {"text": "More About Us", "url": "/about/"}},
        {"type": "band", "kicker": band_kicker or f"Why {topic} Matters", "title": pb_a, "accent": pb_b,
         "text": BAND_TEXT, "image": SECTION_BG, "overlay": "rgba(16,16,17,0.72)"},
        {"type": "benefits", "kicker": "Key Benefits", "title": "Is This A Good Fit", "accent": f"For Your {fit}",
         "text": s[4]["body"][0], "list_title": f"How {topic} Can Help You:", "items": s[4]["items"],
         "button": cta, "frame": "orange", "image": ""},
        {"type": "process", "label": "Process – Doing business with us is easy",
         "title": "Doing Business With Us Is Easy!", "subtitle": PROCESS_SUB,
         "steps": [{"icon": STEP_ICONS[i], "title": re.sub(r"^\d+\.\s*", "", t), "text": d}
                   for i, (t, d) in enumerate(s[5]["subs"])],
         "button": {"text": after_colon(s[5]["body"][-1]), "url": BOOK},
         "image": SECTION_BG, "overlay": "rgba(16,16,17,0.4)"},
        {"type": "media", "title": h1_a, "accent": h1_b, "text": video_text, "video": ""},
        {"type": "audience", "kicker": "Who We Serve", "title": s[7]["heading"].split("—", 1)[1].strip(),
         "cards": [{"title": t, "text": d, "image": ""} for t, d in s[7]["subs"]]},
        {"type": "testimonials", "kicker": "Hear From Our Customers", "title": "What Our Customers Say About Us",
         "shortcode": "[trustindex no-registration=google]", "image": SECTION_BG,
         "overlay": "rgba(16,16,17,0.7)"},
        {"type": "faq", "kicker": "Frequently Asked Questions", "title": f"FAQs About {topic}", "items": faqs},
        {"type": "cta", "title": s[10]["heading"].split("—", 1)[1].strip(), "subtitle": CTA_TEXT,
         "button": {"text": "Schedule Now", "url": BOOK}},
    ]
    return slug, {"title": f"PES – {name}", "slug": f"pes-{slug}", "blocks": blocks}


def main(docx):
    OUT.mkdir(parents=True, exist_ok=True)
    pages = [p for p in parse(docx) if p["name"] not in SKIP]
    assert {p["name"] for p in pages} == set(PAGES), "doc pages do not match PAGES"
    for p in pages:
        slug, data = build_page(p)
        (OUT / f"{slug}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print("wrote", slug)


if __name__ == "__main__":
    main(sys.argv[1])
