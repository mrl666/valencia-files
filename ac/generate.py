import html, json, os, re, sys, time, urllib.request
from urllib.parse import urlparse

ACCOUNT = os.environ["CLOUDFLARE_ACCOUNT_ID"]
TOKEN = os.environ["CLOUDFLARE_API_TOKEN"]
MODEL = "@cf/meta/llama-3.1-8b-instruct"
MAX_PER_PROVINCE = 3
BLOCKED = ["castello.es", "alicante.es", "aytosagunto.es", "vinaros.es",
           "vila-real.es", "ayto.benicassim.es", "unric.org"]
SYSTEM = ("You write short news items for English-speaking residents of Spain. "
          "Use ONLY the facts you are given. Never add numbers, dates, names, places or claims that are not in the facts. "
          "Write in your own words with a new sentence structure. Do not quote more than 5 words in a row. "
          'Reply with JSON only: {"headline": "...", "summary": "..."}. '
          "The headline has at most 16 words. The summary has 2 or 3 sentences. Use plain English.")


def province_key(p):
    k = p.strip().lower().replace("ó", "o")
    if k not in ("alicante", "castellon"):
        sys.exit(f"Unknown province: {p}")
    return k


def parse_notes(path):
    items = []
    raw = open(path, encoding="utf-8").read()
    for block in re.split(r"^\s*---\s*$", raw, flags=re.M):
        block = block.strip()
        if not block:
            continue
        item = {}
        for line in block.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                item[k.strip().lower()] = v.strip()
        missing = [k for k in ("province", "source", "date", "url", "facts") if not item.get(k)]
        if missing:
            sys.exit(f"Notes block is missing {missing}: {block[:60]}")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["date"]):
            sys.exit(f"Date must be YYYY-MM-DD: {item['date']}")
        if not item["url"].startswith("https://"):
            sys.exit(f"URL must start with https://: {item['url']}")
        host = urlparse(item["url"]).netloc.lower()
        for d in BLOCKED:
            if host == d or host.endswith("." + d):
                sys.exit(f"Blocked source, do not use: {item['url']}")
        items.append(item)
    return items


def call_ai(user):
    url = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/run/{MODEL}"
    body = json.dumps({
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "max_tokens": 500, "temperature": 0.3}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    res = data.get("result", {})
    text = res.get("response") or res["choices"][0]["message"]["content"]
    return text, res.get("usage", {}).get("neurons")


def write_item(item):
    prompt = f"Province: {item['province']}\nFacts: {item['facts']}"
    for _ in range(2):
        text, neurons = call_ai(prompt)
        try:
            obj = text if isinstance(text, dict) else json.loads(text[text.index("{"): text.rindex("}") + 1])
            headline, summary = obj["headline"].strip(), obj["summary"].strip()
            if headline and summary:
                return headline, summary, neurons
        except (ValueError, KeyError, AttributeError):
            pass
        time.sleep(2)
    sys.exit(f"The AI did not return valid JSON for: {item['url']}")


def typo(s):
    s = s.replace("'", "’")
    s = re.sub(r'(^|[\s(\[])"', r"\1“", s)
    return s.replace('"', "”")


def nums(s):
    return set(re.findall(r"\d+(?:[.,:]\d+)*", s))


def li(item, headline, summary):
    return (f'    <li>\n'
            f'      <h3><a href="{html.escape(item["url"], quote=True)}" target="_blank" rel="noopener">'
            f'{html.escape(typo(headline), quote=False)}</a></h3>\n'
            f'      <p>{html.escape(typo(summary), quote=False)}</p>\n'
            f'      <span class="src">Source: {html.escape(item["source"], quote=False)} · {item["date"]}</span>\n'
            f'    </li>')


def section(label, ident, lis, credit):
    out = (f'<section>\n  <div class="section-label">{label} <span>province</span></div>\n'
           f'  <ul class="stories" id="{ident}">\n' + "\n".join(lis) + "\n  </ul>\n")
    if credit:
        out += ('  <div class="source-note">Informació obtinguda de la web oficial de l’'
                '<a href="http://www.ajuntamentdebenicarlo.org" target="_blank" rel="noopener">'
                'Ajuntament de Benicarló</a> (Benicarló items)</div>\n')
    return out + "</section>\n"


def main():
    items = parse_notes("ac/notes.md")
    groups = {"alicante": [], "castellon": []}
    for it in items:
        groups[province_key(it["province"])].append(it)
    review, sections = [], []
    for key, label, ident in (("alicante", "🏰 Alicante", "alicante-stories"),
                              ("castellon", "🌊 Castellón", "castellon-stories")):
        chosen = groups[key][:MAX_PER_PROVINCE]
        if len(groups[key]) > MAX_PER_PROVINCE:
            review.append(f"{label}: {len(groups[key])} notes found, only the first {MAX_PER_PROVINCE} used.")
        if len(chosen) < MAX_PER_PROVINCE:
            review.append(f"{label}: only {len(chosen)} item(s), target is {MAX_PER_PROVINCE}.")
        if not chosen:
            continue
        lis, credit = [], False
        for it in chosen:
            h, s, n = write_item(it)
            print(f"{it['url']} -> {n} neurons")
            odd = nums(h + " " + s) - nums(it["facts"] + " " + it["date"])
            if odd:
                review.append(f"CHECK NUMBERS {sorted(odd)} (not in your facts) in: {h}")
            lis.append(li(it, h, s))
            if "ajuntamentdebenicarlo.org" in it["url"]:
                credit = True
        sections.append(section(label, ident, lis, credit))
    open("ac/draft.html", "w", encoding="utf-8").write("\n".join(sections))
    open("ac/review.txt", "w", encoding="utf-8").write(
        "\n".join(review) or "No automatic warnings. Still check every item against its source.")


main()
