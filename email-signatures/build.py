#!/usr/bin/env python3
"""Build the Porter Energy Systems email signatures.

    python3 email-signatures/build.py

Writes one paste-ready HTML file per person, plus index.html: open it in a
browser, click "Copy signature" and paste into Gmail / Outlook / Apple Mail.
Email clients ignore stylesheets, web fonts, clip-path and (often) gradients,
so the layout is tables with inline styles; the angled-corner gradient pieces
are PNGs hosted in the site's Media Library.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parent
IMG = "https://porterenergysystems.com/wp-content/uploads/2026/12/pes-email-sig-"
SITE = "https://porterenergysystems.com/"
INSTAGRAM = "https://www.instagram.com/pec_solar/"
FACEBOOK = "https://www.facebook.com/PorterElectricalContracting/"
REVIEW = ("https://www.google.com/maps/place//@43.1403628,-71.235379,17z/data=!3m1!4b1!4m3!3m2"
          "!1s0x89e261593c11f69d:0x1c59a3dec43fa6bd!12e1?entry=ttu&g_ep=EgoyMDI2MTIxNi4wIKXMDSoASAFQAw%3D%3D")
OFFICE = "(603) 340-0500"
ADDRESS = "38A North Rd. Deerfield, NH 03037"
MAPS = "https://www.google.com/maps/search/?api=1&query=38A+North+Road+Deerfield+NH+03037"

PEOPLE = [
    {"slug": "stephanie-andrews", "first": "Stephanie", "last": "Andrews", "title": "Sales &amp; Marketing",
     "cell": "(603) 937-0646", "email": "sales@porterenergysystems.com"},
    {"slug": "tara-glasgow", "first": "Tara", "last": "Glasgow", "title": "Operations Manager",
     "email": "tara@porterenergysystems.com"},
    {"slug": "chris-porter", "first": "Chris", "last": "Porter", "title": "Owner / Master Electrician",
     "email": "chris@porterenergysystems.com"},
]

BG, AMBER, ORANGE, WHITE, MUTED = "#1B1A1A", "#EAA24E", "#DD7033", "#FFFFFF", "#BDBDBD"
FONT = "Arial, Helvetica, sans-serif"


def tel(num):
    return "tel:+1" + "".join(c for c in num if c.isdigit())


def a(href, text, color=WHITE, extra=""):
    return (f'<a href="{html.escape(href)}" style="color:{color};text-decoration:none;{extra}">{text}</a>')


def line(label, value):
    return (f'<tr><td style="padding:0 0 4px 0;font-family:{FONT};font-size:13px;line-height:18px;color:{WHITE};">'
            f'<span style="color:{AMBER};font-weight:bold;">{label}</span>&nbsp;&nbsp;{value}</td></tr>')


def icon(href, name, alt):
    return (f'<td style="padding:0 6px 0 0;"><a href="{html.escape(href)}" style="text-decoration:none;">'
            f'<img src="{IMG}{name}.png" width="30" height="30" alt="{alt}" '
            f'style="display:block;width:30px;height:30px;border:0;"></a></td>')


def signature(p):
    rows = []
    if p.get("cell"):
        rows.append(line("Cell", a(tel(p["cell"]), p["cell"])))
    rows.append(line("Office", a(tel(OFFICE), OFFICE)))
    if p.get("email"):
        rows.append(line("Email", a("mailto:" + p["email"], p["email"])))
    rows.append(line("Web", a(SITE, "porterenergysystems.com")))
    contact = "".join(rows)
    return f"""<table cellpadding="0" cellspacing="0" border="0" role="presentation" style="border-collapse:collapse;font-family:{FONT};">
<tr><td>
<table cellpadding="0" cellspacing="0" border="0" role="presentation" width="540" bgcolor="{BG}" style="border-collapse:collapse;width:540px;background-color:{BG};">
<tr><td height="4" bgcolor="{ORANGE}" style="height:4px;line-height:4px;font-size:4px;background-color:{ORANGE};background-image:linear-gradient(90deg,{ORANGE},{AMBER} 50%,#F8DA72);">&nbsp;</td></tr>
<tr><td style="padding:24px 26px 22px 26px;">
<table cellpadding="0" cellspacing="0" border="0" role="presentation" style="border-collapse:collapse;">
<tr>
<td width="170" valign="middle" style="width:170px;vertical-align:middle;">{a(SITE, f'<img src="{IMG}logo-animated.gif" width="170" height="50" alt="Porter Energy Systems" style="display:block;width:170px;height:auto;border:0;">')}</td>
<td width="22" style="width:22px;font-size:0;line-height:0;">&nbsp;</td>
<td width="2" bgcolor="{AMBER}" style="width:2px;background-color:{AMBER};background-image:linear-gradient(180deg,{ORANGE},{AMBER} 50%,#F8DA72);font-size:0;line-height:0;">&nbsp;</td>
<td width="22" style="width:22px;font-size:0;line-height:0;">&nbsp;</td>
<td valign="top" style="vertical-align:top;">
<table cellpadding="0" cellspacing="0" border="0" role="presentation" style="border-collapse:collapse;">
<tr><td style="font-family:{FONT};font-size:22px;line-height:26px;font-weight:bold;color:{WHITE};white-space:nowrap;">{p['first']} <span style="color:{AMBER};">{p['last']}</span>&nbsp;<img src="{IMG}verified.png" width="18" height="18" alt="" style="display:inline-block;width:18px;height:18px;border:0;vertical-align:-2px;"></td></tr>
<tr><td style="padding:3px 0 0 0;font-family:{FONT};font-size:11px;line-height:15px;font-weight:bold;letter-spacing:1.6px;text-transform:uppercase;color:{AMBER};">{p['title']}</td></tr>
<tr><td style="padding:9px 0 10px 0;font-size:0;line-height:0;"><img src="{IMG}bar.png" width="60" height="3" alt="" style="display:block;width:60px;height:3px;border:0;"></td></tr>
<tr><td style="padding:0 0 8px 0;font-family:{FONT};font-size:13px;line-height:17px;font-weight:bold;letter-spacing:1px;text-transform:uppercase;color:{WHITE};">Porter Energy Systems</td></tr>
{contact}
<tr><td style="padding:2px 0 12px 0;font-family:{FONT};font-size:12px;line-height:16px;color:{MUTED};">{a(MAPS, ADDRESS, MUTED)}</td></tr>
<tr><td><table cellpadding="0" cellspacing="0" border="0" role="presentation" style="border-collapse:collapse;"><tr>
{icon(SITE, 'web', 'Website')}{icon(INSTAGRAM, 'instagram', 'Instagram')}{icon(FACEBOOK, 'facebook', 'Facebook')}
</tr></table></td></tr>
</table>
</td>
</tr>
</table>
</td></tr>
</table>
</td></tr>
<tr><td style="padding:12px 0 0 0;">{a(REVIEW, f'<img src="{IMG}review.png" width="220" height="40" alt="Happy? Leave a review!" style="display:block;width:220px;height:40px;border:0;">')}</td></tr>
</table>"""


def main():
    cards = []
    for p in PEOPLE:
        sig = signature(p)
        (OUT / f"signature-{p['slug']}.html").write_text(
            f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{p["first"]} {p["last"]} – email signature</title></head>'
            f'<body style="margin:0;padding:24px;background:#ffffff;">\n{sig}\n</body></html>\n')
        cards.append(f'<section><h2>{p["first"]} {p["last"]}</h2>'
                     f'<button onclick="copySig(\'{p["slug"]}\', this)">Copy signature</button>'
                     f'<div class="sig" id="{p["slug"]}">{sig}</div></section>')
    (OUT / "index.html").write_text(INDEX.replace("{cards}", "\n".join(cards)))
    print("wrote", len(PEOPLE), "signatures + index.html")


INDEX = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Porter Energy Systems – Email Signatures</title>
<style>
body{margin:0;padding:32px;font-family:Arial,Helvetica,sans-serif;background:#f2f2f2;color:#222}
h1{margin:0 0 6px;font-size:24px}.lead{margin:0 0 26px;color:#555;max-width:760px;line-height:1.5}
section{margin:0 0 26px;padding:22px;background:#fff;border:1px solid #ddd;max-width:640px}
h2{display:inline-block;margin:0 14px 16px 0;font-size:18px}
button{padding:9px 16px;font-weight:bold;color:#fff;border:0;cursor:pointer;background:linear-gradient(90deg,#DD7033,#EAA24E 50%,#F8DA72)}
.how{max-width:760px;line-height:1.55}.how h3{margin:22px 0 6px}
</style></head><body>
<h1>Porter Energy Systems – Email Signatures</h1>
<p class="lead">Click <b>Copy signature</b>, then paste it into your email program's signature settings
(steps below). The images load from porterenergysystems.com, so don't delete the
"pes-email-sig-…" files from the Media Library.</p>
{cards}
<div class="how">
<h3>Gmail</h3>Settings (gear) → See all settings → General → Signature → Create new → paste → Save Changes at the bottom.
<h3>Outlook (new Outlook / Outlook on the web)</h3>Settings → Accounts → Signatures → New signature → paste → Save. Set it as the default for new messages and replies.
<h3>Outlook (classic Windows)</h3>File → Options → Mail → Signatures → New → paste into the edit box → OK.
<h3>Apple Mail (Mac)</h3>Mail → Settings → Signatures → + → paste, and untick "Always match my default message font".
<h3>iPhone Mail</h3>Copy from this page in Safari on the iPhone, then Settings → Apps → Mail → Signature → paste. If iOS strips the layout, shake to undo once.
</div>
<script>
async function copySig(id, btn){
  const el=document.getElementById(id), html=el.innerHTML;
  try{await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([html],{type:'text/html'}),'text/plain':new Blob([el.innerText],{type:'text/plain'})})]);}
  catch(e){const r=document.createRange();r.selectNodeContents(el);const s=getSelection();s.removeAllRanges();s.addRange(r);document.execCommand('copy');s.removeAllRanges();}
  btn.textContent='Copied ✓';setTimeout(()=>btn.textContent='Copy signature',1800);
}
</script>
</body></html>
"""

if __name__ == "__main__":
    main()
