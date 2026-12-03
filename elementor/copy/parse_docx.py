"""Parse the 20-page website copy Word doc into a list of page dicts."""
import re
import sys

from docx import Document


def clean(s):
    return re.sub(r"\s+", " ", s.replace("’", "’")).strip()


def parse(path):
    doc = Document(path)
    paras = [(p.style.name, clean(p.text)) for p in doc.paragraphs if clean(p.text)]
    pages, cur, sec = [], None, None
    for style, t in paras:
        if style == "Title":
            if t == "Porter Energy Systems":
                continue
            cur = {"name": t, "sections": {}, "order": []}
            pages.append(cur)
            sec = None
        elif cur is None:
            continue
        elif style == "Heading 2":
            m = re.match(r"(\d+)\. (.*)", t)
            sec = int(m.group(1))
            cur["sections"][sec] = {"heading": m.group(2), "body": [], "items": [], "subs": []}
        elif sec is None:
            cur["meta"] = t
        elif style == "Heading 3":
            cur["sections"][sec]["subs"].append([t, ""])
        elif style == "List Bullet":
            cur["sections"][sec]["items"].append(t)
        else:
            s = cur["sections"][sec]
            if s["subs"] and not s["subs"][-1][1]:
                s["subs"][-1][1] = t
            else:
                s["body"].append(t)
    return pages


if __name__ == "__main__":
    import json
    print(json.dumps(parse(sys.argv[1]), indent=1, ensure_ascii=False)[:3000])
