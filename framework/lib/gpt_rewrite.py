"""Systematic ChatGPT pass on the texts written in the deliverables (slides, RIDA, actions file).

Usage:
    gpt_rewrite.py <kind> <in.json> <out.json> [--report report.md]
kind: "slides" (deck and slide texts) or "actions" (actions file: */name, */desc, */impact keys; RIDA tabs).
in.json: {key: text}. out.json: the same keys, the rewritten texts that passed the checks; a rewrite that fails a check
keeps the original text and is listed in the report.

The OpenAI key is read from the environment variable OPENAI_API_KEY, never from a file of the framework. The texts are
sent to the OpenAI API: only texts, never titles of files, people lists or identifiers.

Checks on every rewrite (a failed check keeps the original): same dates, times and numbers; same names and acronyms;
no em dash, en dash or middle dot; no word of « still to do » lost or added (not, still, yet, to confirm...); not much
longer than the original."""
import json
import os
import re
import sys
import urllib.error
import urllib.request

MODEL = os.environ.get("PMF_GPT_MODEL", "gpt-4o")
COMMON = ("Rules: keep every fact, date, number, time, name and acronym exactly; never change the meaning (something "
          "still to do stays still to do, something done stays done); invent nothing; never add a person's name; no em "
          "dash, no en dash, no middle dot; keep dd/mm dates as they are; keep line breaks (\\n). Return a JSON object "
          "with exactly the same keys and the rewritten values.")
PROMPTS = {
    "slides": ("You polish the short texts of a project steering deck, in British English, for executives. Each text is "
               "a clear, well-structured sentence that explains what it describes, with a capital letter and a full stop; "
               "short labels (milestones, workstream names) may stay noun phrases. Keep each text about as short as the "
               "original, never longer than 1.2 times. " + COMMON),
    "actions": ("You polish the texts of a project actions file and its decisions and information tabs, in British "
                "English. Keys ending in /name are titles: short noun phrases naming the topic, no full stop, as short as "
                "now. Keys ending in /desc say what is expected or what was decided, in one or two short sentences, without "
                "ticket steps. Keys ending in /impact explain the consequence or the situation in short sentences; dates "
                "there must stay. " + COMMON),
}
KEEP_WORDS = ["still", "not", "no ", "yet", "to confirm", "to define", "to decide", "nobody", "missing", "open", "only"]


def nums(s):
    return sorted(re.findall(r"\d{1,2}/\d{2}|\d{1,2}:\d{2}|\d+", s))


def proper(s):
    """capitalised words and acronyms, the start of each sentence left out"""
    words = re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][A-Za-z\-]+|\b[A-Z]{2,}\b", s)
    return sorted(set(w for w in words if w not in ("The", "A", "An", "This", "It", "They")))


def check(old, new):
    pr = []
    if nums(old) != nums(new):
        pr.append("numbers")
    lost = [w for w in proper(old) if w not in new]
    if lost:
        pr.append("names: " + ", ".join(lost))
    if re.search("[—–·]", new):
        pr.append("dash")
    for w in KEEP_WORDS:
        if (w in old.lower()) != (w in new.lower()):
            pr.append("meaning: " + w.strip())
    if len(new) > 1.35 * len(old) + 10:
        pr.append("longer")
    return pr


def call(kind, texts):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("OPENAI_API_KEY is not set: ask the user for the key, set it for this command only, never write it to a file")
    body = {"model": MODEL, "temperature": 0.2, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": PROMPTS[kind]}, {"role": "user", "content": json.dumps(texts, ensure_ascii=False)}]}
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=300))
    except urllib.error.HTTPError as e:
        sys.exit(f"OpenAI HTTP {e.code}: {e.read()[:200]!r}")
    return json.loads(r["choices"][0]["message"]["content"])


def main(argv):
    if len(argv) < 3 or argv[0] not in PROMPTS:
        sys.exit(__doc__)
    kind, src, dst = argv[:3]
    rep = argv[argv.index("--report") + 1] if "--report" in argv else None
    texts = json.load(open(src, encoding="utf-8"))
    got = call(kind, texts)
    out, lines, kept, refused = {}, [], 0, 0
    for k, v in texts.items():
        n = got.get(k, v)
        pr = check(v, n) if n != v else []
        out[k] = v if pr else n
        if n != v:
            kept += 0 if pr else 1
            refused += 1 if pr else 0
            lines.append(f"| {k} | {v.replace(chr(10), ' ')} | {n.replace(chr(10), ' ')} | {'refused: ' + '; '.join(pr) if pr else 'kept'} |")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if rep:
        open(rep, "w", encoding="utf-8").write("| Key | Before | ChatGPT | Result |\n|---|---|---|---|\n" + "\n".join(lines) + "\n")
    print(f"{len(texts)} texts, {kept} rewritten, {refused} refused by the checks, {len(texts) - kept - refused} unchanged")


if __name__ == "__main__":
    main(sys.argv[1:])
