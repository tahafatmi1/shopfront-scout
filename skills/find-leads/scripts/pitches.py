"""Decide whether a business is a good lead, and write its pitch from what was found on its website."""
import json, re, urllib.parse, urllib.request
from datetime import date

import sites

OPT_OUT = "If you'd rather not hear from me again, just reply and say so, and I won't write."
STRONG = {"hijacked", "parked", "bad_cert", "no_https", "no_mobile", "old", "dead"}
BLOCKED = re.compile(r"just a moment|checking your browser|captcha|access denied|attention required|verify you are human|enable javascript and cookies|are you a robot|request unsuccessful|403 forbidden|suspected phishing", re.I)
SPAM = re.compile(r"\b(casino|slots?|gambling|betting|togel|judi|poker|sportsbook|bandar|viagra|cialis|porn|escort)\b", re.I)
EMAIL = re.compile(r"(?<![\w.+/-])[A-Za-z0-9][\w.+-]{0,40}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,10}(?![\w@-])")
JUNK = re.compile(r"\.(png|jpe?g|gif|webp|svg|css|js)$|example|sentry|wixpress|godaddy|yourdomain|domain\.com|email\.com|test@|user@|your?name|noreply|no-reply|privacy|abuse|webmaster|squarespace|wordpress|sample|@sentry|filler", re.I)
SKIP_SITE = re.compile(r"\.(gov|edu|mil)$|\.(k12|state)\.", re.I)
COMMON = set("the and inc llc ltd company co corp group services service shop store center centre salon spa nails nail hair beauty barber dental dentistry dentist family "
             "plumbing roofing electric electrical heating cooling air conditioning hvac auto automotive repair body landscaping lawn care restaurant cafe coffee grill bar kitchen "
             "bakery florist flowers flower photography photo studio gym fitness veterinary animal hospital clinic chiropractic wellness health tax accounting cpa pet grooming "
             "boutique law firm office attorney north south east west of at by for my new best city".split())


def words(b):
    town = set(re.findall(r"[a-z]+", b["city"].lower()))
    return [w for w in re.findall(r"[a-z]{3,}", b["name"].lower()) if w not in COMMON | town]


def theirs(b, final, raw, page):
    """The site must show this business's phone, address or distinctive name."""
    if sites.proves(raw, b):
        return True
    text = " ".join([page.title, *page.text, sites.domain(final)]).lower()
    own = words(b)
    return bool(own) and all(w in text for w in own[:2])


def gone(site):
    """A second opinion from public DNS that this web address no longer exists."""
    try:
        return json.loads(sites.fetch(f"https://dns.google/resolve?name={site}&type=A", timeout=8)[1]).get("Status") == 3
    except Exception:
        return False


def phone_ready(url):
    """Some older sites send phones to a separate mobile version, so ask for the page as a phone would."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14; Mobile) " + sites.UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return sites.domain(r.url) != sites.domain(url) or b"viewport" in r.read(600_000).lower()
    except Exception:
        return True  # not sure, so don't claim it


_mx = {}


def takes_mail(email):
    host = email.rpartition("@")[2].lower()
    if sites.FREE_EMAIL.search(host):
        return True
    if host not in _mx:
        try:
            _mx[host] = any(json.loads(sites.fetch(f"https://dns.google/resolve?name={host}&type=MX", timeout=8)[1]).get("Answer") or [])
        except Exception:
            _mx[host] = False
    return _mx[host]


def good_email(found, b, site):
    """Best address that belongs to the business, not to their web designer or a template."""
    listed = b["email"].strip().lower()
    out = []
    for e in dict.fromkeys(x.lower().strip(".") for x in [*found, listed] if x):
        host = e.rpartition("@")[2]
        own = host == site or host.endswith("." + site)
        if EMAIL.fullmatch(e) and not JUNK.search(e) and (own or sites.FREE_EMAIL.search(host) or e == listed and any(w in host for w in words(b))):
            out.append((not own, e))
    return next((e for _, e in sorted(out, key=lambda x: x[0]) if takes_mail(e)), "")


def emails_on(raw, page):
    return [sites.mailto(page), *EMAIL.findall(" ".join(page.text)), *re.findall(r'"email"\s*:\s*"(?:mailto:)?([^"]+@[^"]+)"', raw)]


def check(b):
    """Return the finished lead, or the reason it was skipped."""
    site = sites.domain(b["url"])
    try:
        codes, note, _ = sites.check_site(b)
    except Exception as e:
        return f"error {type(e).__name__}"
    final, raw = b.pop("page", (b["url"], ""))
    if codes is None:
        return "could not check"
    codes = [c for c in codes if c in sites.CHECKS]
    page, facts = sites.parse(raw), {"site": site, "went": sites.domain(final)}
    text = " ".join(" ".join(page.text).split())
    if raw and len(text) < 2500 and BLOCKED.search(page.title + " " + text):
        return "blocked our check"
    if codes == ["social_only"]:
        return "only a social page"
    if "hijacked" in codes:
        facts["spam"] = bool(SPAM.search(page.title)) or len(SPAM.findall(text[:6000])) >= 5
        if not facts["spam"]:
            return "forwards to another site"  # often just a rename or new owner
    elif "parked" in codes:
        if not re.search(r"for sale|buy this domain|parked free|under construction|coming soon", raw, re.I):
            return "empty page"
        facts["sale"] = bool(re.search(r"for sale|buy this domain|parked free", raw, re.I))
    elif "dead" in codes:
        if not gone(site):
            return "could not check"
        if sites.find_site(b, b["city"]):
            return "has a newer site"
    elif "bad_cert" not in codes:
        if len(text) < 200:
            return "page needs scripts"
        if not theirs(b, final, raw, page):
            return "site may not be theirs"
        years = [int(y) for m in re.findall(r"(?:©|copyright)[^.|]{0,40}", text, re.I) for y in re.findall(r"\b(?:19|20)\d\d\b", m)]
        facts["year"] = max(years, default=0)
        if "old" in codes and facts["year"] > date.today().year - 3:
            codes.remove("old")
        if "no_mobile" in codes and phone_ready(final):
            codes.remove("no_mobile")
        facts["title"] = re.sub(r"\s+", " ", page.title).strip()
    seo = "no_title" in codes or "no_desc" in codes and len({"no_contact", "no_h1", "alt", "no_schema"} & set(codes)) >= 2
    if not STRONG & set(codes) and not seo:
        return "website is fine"
    found = emails_on(raw, page) if raw and "hijacked" not in codes and "parked" not in codes else []
    if raw and not any(found) and "hijacked" not in codes:
        link = next((h for h in page.links if re.search(r"contact|about", h, re.I)), "")
        full = urllib.parse.urljoin(final, link)
        if link and sites.domain(full) == sites.domain(final) and full.startswith("http"):
            try:
                if sites.allowed(full):
                    sub = sites.fetch(full, timeout=10)[1]
                    found = emails_on(sub, sites.parse(sub))
            except Exception:
                pass
    email = good_email(found, b, site)
    phone = tidy_phone(b["phone"])
    severe = {"hijacked", "no_mobile", "bad_cert"} & set(codes) or {"no_https", "old"} <= set(codes)
    if not email and not (phone and severe):
        return "no way to contact" if not phone else "phone only, small problem"
    level = "3 Check first" if {"dead", "parked"} & set(codes) else "1 Send first" if severe and email else "2 Send next"
    return {**b, "codes": codes, "facts": facts, "email": email, "phone": phone, "level": level, "final": final if raw and "hijacked" not in codes else b["url"]}


def tidy_name(name):
    name = re.split(r"\s+[|–—]\s+|\s+-\s+|, (?=LLC|Inc|PLLC|P\.?C|PA\b|DDS|DMD)", " ".join(name.split()))[0]
    name = re.sub(r"[\s,]+(LLC|L\.L\.C\.?|Inc\.?|PLLC|P\.?L\.?L\.?C\.?|Ltd\.?|Corp\.?)$", "", name, flags=re.I).strip()
    if name.isupper() and len(name) > 5:
        name = " ".join(w.capitalize() if len(w) > 3 else w if len(w) < 3 or not re.search("[AEIOU]", w) else w.capitalize() for w in name.split())
    return re.sub(r"[\[\]{}<>]", "", name)


def pitch(b, niche, offer):
    f, codes, name, town = b["facts"], b["codes"], tidy_name(b["name"]), b["city"].split(",")[0]
    site, who, people = f["site"], niche["label"], niche["customers"]
    n = sum(map(ord, b["id"]))
    say = lambda *options: options[n % len(options)]
    title, year = f.get("title", "")[:70], f.get("year")
    lead = next(c for c in ("hijacked", "parked", "dead", "bad_cert", "no_mobile", "no_https", "old", "no_title", "no_desc") if c in codes)
    subject, first, short, call = {
        "hijacked": lambda: (f"{site} is opening someone else's website",
            f"I clicked the website listed for {name} in {town}, {site}, and it took me to a gambling or spam page at {f['went']}. You may already know, but if not, anyone who finds you that way sees the same thing.",
            f"I opened {site} from your listing and it went to a spam page instead of {name}", f"the website on your listing, {site}, opens a spam page instead of your business"),
        "parked": lambda: (f"{site} isn't showing your business",
            f"I was looking at {who} in {town} and opened {site}, the website listed for {name}. " + ("It shows a page saying the web address is for sale or parked, with nothing about you." if f.get("sale") else "It shows an under construction or coming soon page, so there's nothing yet about what you do or how to reach you."),
            f"I opened {site} and there's only a placeholder page, with nothing about {name}", f"your website, {site}, only shows a placeholder page"),
        "dead": lambda: (f"{site} isn't loading",
            f"I tried to open {site}, the website listed for {name} in {town}, and it wouldn't load. If you have a newer address, your listing still points to the old one.",
            f"I tried {site} from your listing and it wouldn't load", f"the website on your listing, {site}, isn't loading"),
        "bad_cert": lambda: (f"Security warning on {site}",
            f"I opened {site} while looking at {who} in {town}, and its security certificate isn't valid. Most browsers will show visitors a full-page warning before they can reach you.",
            f"{site} has an invalid security certificate, so browsers can warn people away", f"browsers can show a security warning when people open {site}"),
        "no_mobile": lambda: (say(f"{site} on a phone", f"How {name} looks on a phone", f"{name}: your site on phone screens"),
            say(f"I was looking at {who} in {town} and opened {site}. The site isn't set up for phone screens, so on a phone the full desktop page is shrunk down and people have to pinch and zoom to read it.",
                f"I came across {name} while looking at {who} in {town}. Your website, {site}, was built for desktop screens only. On a phone the text comes out tiny, and visitors have to zoom in to find anything.",
                f"I took a look at {site} and noticed it doesn't adjust to phone screens. Someone looking for {who} in {town} on their phone gets the whole desktop page squeezed to fit."),
            f"I opened {site} and noticed it isn't set up for phones, so the text comes out tiny", f"your website, {site}, isn't set up for phone screens"),
        "no_https": lambda: (say(f"\"Not secure\" on {site}", f"{name}: a quick note about your website's security"),
            say(f"I was looking at {who} in {town} and opened {site}. It doesn't have a working secure connection, so browsers can label it \"Not secure\" right beside your name.",
                f"I came across {name} while looking at {who} in {town}. Your website, {site}, loads without a secure connection, and browsers can mark that as \"Not secure\" at the top of the page."),
            f"I noticed {site} loads without a secure connection, so browsers can label it \"Not secure\"", f"browsers can label your website, {site}, as not secure"),
        "old": lambda: (f"{site} still says {year}",
            f"I was looking at {who} in {town} and opened {site}. The footer still says {year}, which can make people wonder whether {name} is still open.",
            f"I noticed the footer on {site} still says {year}", f"the footer on your website still says {year}"),
        "no_title": lambda: (say(f"How {name} shows up on Google", f"{site} in search results"),
            f"I was looking at {who} in {town} and opened {site}. " + (f"The page title, which is the headline Google usually shows, is just \"{title}\". It doesn't say what you do or where you are." if title else "The homepage has no page title, which is the headline Google usually shows in search results."),
            f"I noticed the page title on {site}, the headline Google usually shows, " + (f"is just \"{title}\"" if title else "is missing"), f"the title Google shows for {site} doesn't say what you do or where you are"),
        "no_desc": lambda: (say(f"How {name} shows up on Google", f"{site} in search results"),
            f"I was looking at {who} in {town} and opened {site}. The homepage has no search description, so Google has to pick its own text to show under your name instead of the message you'd choose.",
            f"I noticed {site} has no search description, so Google picks its own text to show under your name", f"{site} has no description for Google to show in search results"),
    }[lead]()
    more = []
    if lead != "no_https" and "no_https" in codes:
        more.append("it has no working secure connection, so browsers can label it \"Not secure\"")
    if lead != "old" and "old" in codes and year:
        more.append(f"the footer still says {year}")
    if lead != "no_title" and "no_title" in codes:
        more.append(f"the page title is just \"{title}\", which doesn't tell Google what you do" if title else "the homepage has no title for Google to show")
    if lead != "no_desc" and "no_desc" in codes:
        more.append("there's no description for search results")
    if "no_contact" in codes:
        more.append("I didn't see a tap-to-call number, email link or form on the homepage")
    if lead == "no_desc" and "no_h1" in codes and len(more) < 2:
        more.append("the page has no main heading for search engines to read")
    if "no_share" in codes and len(more) < 2:
        more.append("links to it have no set preview image when someone shares them")
    more = more[:2]
    extra = "" if not more else say("A couple of other things stood out: ", "I also noticed that ") + ", and ".join(more) + "." if len(more) > 1 else f"I also noticed that {more[0]}."
    cost = say(f"That's an easy way to lose {people} to the next name on the list.", f"For someone choosing between {who}, that can be enough to move on.", f"Small things like this can quietly cost you {people}.")
    help_ = {"hijacked": "We can help you work out what happened to the address, put up a clean site you control, and correct the listing.",
             "parked": "We can put up a simple, good-looking site with your services, photos and contact details.",
             "dead": "We can get a working site up for you and point your listings to it.",
             "bad_cert": "We can fix the certificate and check that the rest of the site is in good shape.",
             "no_mobile": say("We can rebuild it so it reads well on any phone, with your number one tap away.", "We can give you a modern version that works on every screen and makes it easy to get in touch."),
             "no_https": "We can set up the secure connection and refresh the site at the same time.",
             "old": "We can bring the site up to date and make it easier to find on Google.",
             "no_title": f"We can rewrite the titles and descriptions so people searching for {who} in {town} see what you offer.",
             "no_desc": f"We can write titles and descriptions that give people searching for {who} in {town} a reason to click."}[lead]
    ask = say(f"Would you like me to send a short outline of what I'd change for {name}?", "Would it help if I sent a quick sketch of how it could look? There's no charge for that.", "Shall I send over two or three specific suggestions? They're free and there's no obligation.")
    body = "\n\n".join(x for x in (first, " ".join(x for x in (extra, cost) if x), help_ + " " + ask) if x)
    return {"W": f"{name} team", "S": subject, "E": body,
            "D": f"Hi! {short}. We handle {offer} for small businesses, and could sort that out for you. Want me to send a few ideas?",
            "C": f"Hi, I'm calling for the owner of {name}. I noticed that {call}. Did you know about that? We fix this kind of thing for small businesses, and I can explain what it would take in two minutes."}


def to_row(b, key, niche, sender, offer):
    p, f = pitch(b, niche, offer), b["facts"]
    _, services = sites.rank(b["codes"])
    wrong = {"hijacked": f"Web address now opens a spam page at {f['went']}", "old": f"Footer still says {f.get('year')}",
             "no_title": f"Page title is only \"{f['title'][:70]}\"" if f.get("title") else "No page title"}
    first = {"hijacked": f"Open {f['site']} to confirm it still goes to a spam page.", "parked": "Open the site to confirm, then search the name for a newer website.",
             "dead": "Open the site to confirm, then search the name: they may have closed or have a newer website.", "bad_cert": "Open the site to confirm the browser warning."}
    note = next((v for c, v in first.items() if c in b["codes"]), "Open the site for a few seconds to confirm nothing has changed.")
    need = missing(sender)
    row = [b["level"], tidy_name(b["name"]), "New", "", "Email" if b["email"] else "Call", b["email"], b["phone"],
           "\n".join("- " + wrong.get(c, sites.CHECKS[c][2]) for c in sorted(b["codes"], key=lambda c: -sites.CHECKS[c][1])), services[0], ", ".join(services[1:]), note,
           p["S"], email_text(p, sender, offer), p["D"], p["C"], "Add " + ", ".join(need) if need else "Nothing", b["final"][:300], b["address"], key.replace("-", " ").capitalize(), b["city"].split(",")[0], b["id"]]
    return [re.sub(r"[\x00-\x08\x0b-\x1f\ufffd]", "", v) for v in row]


def choose(places, categories, limit, city, seen, known):
    """Businesses worth checking next: own website, a way to contact them, and not seen before."""
    out = []
    for b in sites.tidy(sites.from_overture(places, categories)):
        site = sites.domain(b["url"])
        if (site and not b["guessed"] and (b["phone"] or b["email"]) and not sites.on_site(b["url"], sites.NOT_OWN_SITE) and not SKIP_SITE.search(site) and site not in seen
                and not re.search(r"/(locations?|stores?|offices?|agents?)/", b["url"], re.I) and not sites.keys(b["name"], b["phone"], b["url"], b["address"]) & known):
            out.append({**b, "city": city})
    out.sort(key=lambda b: (not b["url"].lower().startswith("http://"), not b["email"]))  # older addresses are likelier to need work
    return out[:limit]


def tidy_phone(v):
    """US and Canadian numbers as (512) 555-0100. Other countries stay as listed."""
    d = re.sub(r"\D", "", v)
    if len(d) == 10 or len(d) == 11 and d[0] == "1":
        return f"({d[-10:-7]}) {d[-7:-4]}-{d[-4:]}"
    return v.strip() if v.strip().startswith("+") and len(d) >= 8 else ""


def email_text(p, sender, offer):
    sign = sites.signature(sender)
    return f"Hi {p['W']},\n\n{p['E']}\n\nWe handle {offer} for small businesses.\n\nThank you" + (f",\n{sign}" if sign else ".") + f"\n\n{OPT_OUT}"


def missing(sender):
    names = {"name": "your name", "business": "business name", "phone": "phone", "address": "postal address"}
    return [t for k, t in names.items() if not sender.get(k, "").strip()]
