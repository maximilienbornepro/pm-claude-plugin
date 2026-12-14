"""Translate every text run of a PPTX with ChatGPT, keeping the layout and the formatting of each run.

Usage: pptx_translate.py in.pptx out.pptx [--lang French]
Key in OPENAI_API_KEY (never in a file). Dates, numbers, names and product terms are kept; a translation that changes a
number or adds a dash keeps the original run."""
import json, os, re, sys, urllib.request
from pptx import Presentation
sys.path.insert(0, os.path.dirname(__file__))
import gpt_rewrite as G  # noqa: E402

KEEP = ("QA, UAT, Dev test, STG Live, STG Test, staging, content, MFE, SFCC, Okta, Akamai, Vault, Contentful, KAP, Gate 1, "
        "go-live, go / no-go, KORE, Core Platform, Figma, OTP, Saint Laurent, Balenciaga, Bottega Veneta, McQueen, YSL, BAL, BV, AMQ")


def runs(prs):
    for s in prs.slides:
        for sh in s.shapes:
            frames = [sh.text_frame] if sh.has_text_frame else []
            if sh.has_table:
                frames += [c.text_frame for r in sh.table.rows for c in r.cells]
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        if re.search(r"[A-Za-z]{2,}", r.text):
                            yield r


def main(src, dst, lang="French"):
    prs = Presentation(src)
    rr = list(runs(prs))
    texts = {str(i): r.text for i, r in enumerate(rr)}
    system = (f"Translate these short texts of a steering deck into {lang}, natural and concise, as a business deck would read. "
              f"Keep dates (dd/mm), times, numbers, people's names, House names and these product terms in English: {KEEP}. "
              "Keep capitals at the start, keep the same punctuation at the end, keep leading or trailing spaces; no em dash, "
              "no en dash, no middle dot; invent nothing. Small capitals labels stay short. Return a JSON object with the same keys.")
    out = {}
    keys = list(texts)
    for k0 in range(0, len(keys), 150):
        chunk = {k: texts[k] for k in keys[k0:k0 + 150]}
        body = {"model": G.MODEL, "temperature": 0.1, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(chunk, ensure_ascii=False)}]}
        req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
        out.update(json.loads(json.load(urllib.request.urlopen(req, timeout=300))["choices"][0]["message"]["content"]))
    kept = 0
    for k, r in zip(keys, rr):
        t = out.get(k)
        if not t or G.nums(texts[k]) != G.nums(t) or re.search("[—–·]", t):
            kept += 1
            continue
        o = texts[k]  # keep the spaces around the run (a bold lead followed by its sentence)
        r.text = o[:len(o) - len(o.lstrip())] + t.strip() + o[len(o.rstrip()):]
    prs.save(dst)
    print(f"{len(rr)} runs, {len(rr) - kept} translated, {kept} kept as they were")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[1], a[a.index("--lang") + 1] if "--lang" in a else "French")
