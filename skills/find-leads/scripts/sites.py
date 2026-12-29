"""Find businesses in open listings, and open their websites to look for problems.

Business data: Overture Maps Foundation (overturemaps.org). Place search: (c) OpenStreetMap contributors.
"""
import gzip, hashlib, html, json, re, socket, ssl, sys, time
import zlib, urllib.error, urllib.parse, urllib.request, urllib.robotparser
from collections import Counter
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser

UA = "ShopfrontScout/1.0 (checks small business websites on request)"
SOCIAL = ("facebook.com", "instagram.com", "tiktok.com", "linkedin.com", "youtube.com", "twitter.com", "x.com", "pinterest.com")
MIN_CONFIDENCE = 0.6  # how sure Overture is that a place exists, from 0 to 1
NOT_OWN_SITE = SOCIAL + ("yelp.com", "linktr.ee", "tripadvisor.com", "vagaro.com", "styleseat.com", "booksy.com", "schedulicity.com",
    "fresha.com", "squareup.com", "groupon.com", "locality.com", "yellowpages.com", "mapquest.com", "google.com", "goo.gl")
FREE_EMAIL = re.compile(r"^(gmail|googlemail|yahoo|ymail|rocketmail|hotmail|outlook|live|msn|icloud|me|mac|aol|proton|protonmail|gmx|mail|zoho|yandex|"
    r"sbcglobal|att|bellsouth|comcast|verizon|cox|charter|spectrum|earthlink|btinternet|btconnect|sky|virginmedia|talktalk|shaw|rogers|telus|bigpond|optusnet)\.|\.rr\.com$")
# code: (service, points, what the report says, what the pitch says)
CHECKS = {
    "no_site":     ("Web design", 60, "No website listed", "I couldn't find a website for you, so people searching online may be missing you"),
    "social_only": ("Web design", 60, "Uses a social, booking or directory page instead of a website", "your web link goes to a social, booking or directory page rather than a site of your own"),
    "dead":        ("Web design", 70, "Website did not load", "the website listed for you didn't load when I tried it"),
    "hijacked":    ("Web design", 80, "Web address now opens an unrelated website", "your web address now sends visitors to a website that has nothing to do with you"),
    "parked":      ("Web design", 65, "Website is empty or a placeholder", "your website shows an empty or placeholder page"),
    "bad_cert":    ("Web design", 35, "Security certificate problem", "browsers may show visitors a security warning on your website"),
    "no_https":    ("Web design", 25, "No secure (https) connection", "your website doesn't use a secure connection, so browsers can label it \"Not secure\""),
    "no_mobile":   ("Web design", 30, "Not set up for phones", "your website isn't set up to fit phone screens"),
    "old":         ("Web design", 15, "Footer year is out of date", "the copyright year on your website is out of date"),
    "slow":        ("Web design", 10, "Slow to respond in our test", "your website was slow to respond when I opened it"),
    "no_title":    ("SEO", 15, "Missing or generic page title", "your homepage title doesn't tell Google what you do"),
    "no_desc":     ("SEO", 12, "No search description", "your homepage has no description for search results"),
    "no_h1":       ("SEO", 6, "No main heading", "your homepage has no main heading for search engines to read"),
    "no_schema":   ("SEO", 6, "No business data for search engines", "your website doesn't include the business details format search engines look for"),
    "alt":         ("SEO", 5, "Most images have no description", "most of your images have no text description"),
    "no_track":    ("Marketing", 8, "No visitor tracking seen", "I didn't see any visitor tracking, so it may be hard to tell which marketing works"),
    "no_social":   ("Marketing", 8, "No social links on homepage", "your homepage doesn't link to any social profiles"),
    "no_contact":  ("Marketing", 8, "No tap-to-call, email link or form on homepage", "your homepage has no tap-to-call button, email link or form"),
    "no_share":    ("Graphics", 8, "No preview image when shared", "links to your website have no set preview image when shared"),
    "no_icon":     ("Rebranding", 8, "No browser tab icon", "your website has no logo icon in the browser tab"),
}


def fetch(url, data=None, timeout=15, limit=2_000_000):
    """Return (final url, body text, seconds)."""
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip", "Accept-Language": "en"})
    start = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        secs, parts, size = time.time() - start, [], 0
        while size < limit and (part := r.read1(65536)):
            parts.append(part)
            size += len(part)
            if time.time() - start > timeout * 3:  # some sites drip data for ever
                raise TimeoutError("too slow")
        body = b"".join(parts)[:limit]
        if r.headers.get("Content-Encoding") == "gzip":
            body = zlib.decompressobj(31).decompress(body, limit * 4)
        return r.url, body.decode(r.headers.get_content_charset() or "utf-8", "replace"), secs


def locate(city):
    q = urllib.parse.urlencode({"q": city, "format": "jsonv2", "limit": 5})
    hits = json.loads(fetch("https://nominatim.openstreetmap.org/search?" + q, timeout=30)[1])
    if not hits:
        sys.exit(f'Could not find a place called "{city}". Try adding the state or country.')
    place = next((h for h in hits if h["osm_type"] == "relation"), hits[0])
    south, north, west, east = map(float, place["boundingbox"])
    if north - south > 1.5 or east - west > 2.5:
        sys.exit(f"{place['display_name']} is too large to search at once. Use a city or town.")
    if north - south < 0.05:  # a single point or tiny place: widen to a few miles
        lat, lon = float(place["lat"]), float(place["lon"])
        south, north, west, east = lat - 0.05, lat + 0.05, lon - 0.08, lon + 0.08
    return place["display_name"], f"{south:.4f},{west:.4f},{north:.4f},{east:.4f}"


def domain(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def on_site(url, sites):
    return any(domain(url) == s or domain(url).endswith("." + s) for s in sites)


def clean_url(raw):
    url = raw.split(";")[0].strip()
    if not url:
        return ""
    if not re.match(r"https?://", url, re.I):
        url = "http://" + url
    try:
        return url if domain(url) and "." in domain(url) else ""
    except ValueError:
        return ""


def overture(box, folder):
    """All Overture places in the box. Downloaded once, kept 30 days and shared by every niche."""
    cache = folder / ".cache" / ("overture-" + hashlib.sha256(box.encode()).hexdigest()[:12] + ".json.gz")
    if cache.exists() and time.time() - cache.stat().st_mtime < 30 * 86400:
        return json.loads(gzip.decompress(cache.read_bytes()))
    import pyarrow.compute as pc
    from overturemaps import core
    print("Downloading this city's business listings. This happens once a month per city", flush=True)
    south, west, north, east = map(float, box.split(","))
    query = core._prepare_query("place", (west, south, east, north), connect_timeout=20, request_timeout=60)
    if query is None:
        return []
    dataset, inside = query
    f, have = pc.field, set(dataset.schema.names)
    columns = {"id": f("id"), "name": f("names", "primary"), "cat": f("taxonomy", "primary"), "path": f("taxonomy", "hierarchy"),
               "lon": f("bbox", "xmin"), "lat": f("bbox", "ymin"), "brand": f("brand")}
    columns.update({c: f(c) for c in ("operating_status", "confidence", "websites", "socials", "emails", "phones", "addresses") if c in have})
    places, start = [], time.time()
    for batch in dataset.to_batches(columns=columns, filter=inside, batch_readahead=4, fragment_readahead=2):
        for x in batch.to_pylist():
            a, brand = (x.get("addresses") or [{}])[0] or {}, x["brand"] or {}
            places.append({"id": x["id"], "name": x["name"] or "", "cats": list(dict.fromkeys([*(x["path"] or []), x["cat"]])),
                           "status": x.get("operating_status"), "confidence": x.get("confidence"), "lat": x["lat"], "lon": x["lon"],
                           "brand": bool(brand.get("wikidata") or (brand.get("names") or {}).get("primary")),
                           "address": ", ".join(v for v in (a.get("freeform"), a.get("locality"), a.get("postcode")) if v),
                           **{k: x.get(k) or [] for k in ("websites", "socials", "emails", "phones")}})
    print(f"Downloaded {len(places)} listings in {time.time() - start:.0f} seconds")
    if places:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(gzip.compress(json.dumps(places).encode()))
    return places


def digits(phone):
    return re.sub(r"\D", "", phone)[-10:]


def keys(name, phone="", url="", address=""):
    """Ways to recognise the same business in two lists."""
    name = re.sub(r"[^\w]+", "", name.lower())
    out = {("phone", digits(phone))} if len(digits(phone)) >= 7 else set()
    if url and not on_site(url, NOT_OWN_SITE):
        out.add(("site", domain(url)))
    street = address.split(",")[0].strip().lower()
    if street:
        out.add(("street", name, street))
    return out or {("name", name)}


def from_overture(places, categories):
    want = set(categories)
    for p in places:
        if not p["name"] or not want & set(p["cats"]) or (p["status"] or "open") != "open" or (p["confidence"] or 0) < MIN_CONFIDENCE:
            continue
        sites = [u for u in map(clean_url, p["websites"]) if u]
        own = [u for u in sites if not on_site(u, NOT_OWN_SITE)]
        social = [u for u in sites if u not in own] + [u for u in map(clean_url, p["socials"]) if u]
        yield {"id": "overture/" + p["id"], "name": p["name"].strip(), "url": own[0] if own else "", "social": social[0] if social else "",
               "phone": next(iter(p["phones"]), ""), "email": next(iter(p["emails"]), ""), "address": p["address"], "chain": p["brand"],
               "map": f"https://www.openstreetmap.org/?mlat={p['lat']:.6f}&mlon={p['lon']:.6f}#map=19/{p['lat']:.6f}/{p['lon']:.6f}"}


def email_site(email):
    """info@oakdental.com suggests a website the listing left out."""
    host = email.rpartition("@")[2].lower().strip()
    return "" if not host or FREE_EMAIL.search(host) else clean_url("https://" + host)


def tidy(businesses, chains=False):
    """Remove duplicates and chains."""
    businesses = [{**b, "guessed": False} for b in businesses]
    for b in businesses:
        if not b["url"] and email_site(b["email"]):
            b.update(url=email_site(b["email"]), guessed=True)
    # One website used at three or more addresses is usually a chain.
    places = {}
    for b in businesses:
        if b["url"] and not on_site(b["url"], NOT_OWN_SITE):
            places.setdefault(domain(b["url"]), set()).add(re.sub(r"\W+", " ", b["address"].split(",")[0].lower())[:14])
    found, seen = [], set()
    # Keep the most complete copy of a duplicate, preferring a listed website to a guessed one.
    for b in sorted(businesses, key=lambda b: (b["guessed"], -sum(bool(b[k]) for k in ("url", "phone", "email", "address")))):
        k = keys(b["name"], b["phone"], b["url"], b["address"])
        chain = b["chain"] or len(places.get(domain(b["url"]), ())) >= 3
        if not k & seen and (chains or not chain):
            found.append(b)
        seen |= k
    return found


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.meta, self.links, self.title, self.text = {}, [], "", []
        self.h1 = self.imgs = self.no_alt = self.forms = 0
        self.icon, self._in, self._svg = "", None, False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if self._svg:  # icons carry their own <title>, which is not the page title
            return
        if tag in ("script", "style", "title"):
            self._in = tag
        elif tag == "meta":
            self.meta[(a.get("name") or a.get("property") or "").lower()] = a.get("content", "").strip()
        elif tag == "a":
            self.links.append(a.get("href", "").strip())
        elif tag == "link" and "icon" in a.get("rel", "").lower():
            self.icon = a.get("href", "")
        elif tag == "svg":
            self._svg = True
        elif tag == "h1":
            self.h1 += 1
        elif tag == "form":
            self.forms += 1
        elif tag == "img":
            self.imgs += 1
            self.no_alt += "alt" not in a

    def handle_endtag(self, tag):
        if tag == "svg":
            self._svg = False
        elif tag == self._in:
            self._in = None

    def handle_data(self, d):
        if self._in == "title":
            self.title += d
        elif not self._in and not self._svg:
            self.text.append(d)


parse = lru_cache(64)(Page)  # each page is looked at several times


def inspect(raw, final_url, secs, icon_ok=True, year=None):
    """Return (problem codes, note, parsed page) for a homepage that loaded."""
    year, p, low = year or date.today().year, parse(raw), raw.lower()
    text = " ".join(" ".join(p.text).split())
    if len(text) < 1500 and re.search(r"domain (name )?(is|may be) for sale|buy this domain|parked free|site is under construction|website coming soon", low):
        return ["parked"], "", p
    if len(text) < 200 and re.search(r"<frame|http-equiv=[\"']?refresh", low):
        return None, "The page passes visitors on to another one. Look at it yourself", p
    if len(text) < 30 and "<script" not in low and "<img" not in low:
        return ["parked"], "Open the site to confirm it is empty", p
    bad = []
    if not final_url.startswith("https:"):
        bad.append("no_https")
    if "viewport" not in p.meta:
        bad.append("no_mobile")
    years = [int(y) for m in re.findall(r"(?:©|copyright)[^.|]{0,40}", text, re.I) for y in re.findall(r"\b(?:19|20)\d\d\b", m)]
    if years and max(years) <= year - 2:
        bad.append("old")
    if secs > 4:
        bad.append("slow")
    title = p.title.strip()
    if len(title) < 5 or title.lower() in ("home", "homepage", "home page", "index", "untitled", "welcome"):
        bad.append("no_title")
    if not p.meta.get("description"):
        bad.append("no_desc")
    if "schema.org" not in low:
        bad.append("no_schema")
    if not re.search(r"googletagmanager|google-analytics|gtag\(|fbq\(|connect\.facebook|plausible|matomo|clarity\.ms|hotjar|hs-scripts", low):
        bad.append("no_track")
    if not p.meta.get("og:image"):
        bad.append("no_share")
    if not p.icon and not icon_ok:
        bad.append("no_icon")
    if len(text) < 200:  # built by scripts: page content is not in the source, so don't judge it
        return bad, "Page content loads by script, so headings, images and links were not checked", p
    if not p.h1:
        bad.append("no_h1")
    if p.imgs >= 4 and p.no_alt > p.imgs / 2:
        bad.append("alt")
    if not any(on_site(h, SOCIAL) for h in p.links if h.startswith("http")):
        bad.append("no_social")
    if not p.forms and not any(h.lower().startswith(("tel:", "mailto:")) for h in p.links):
        bad.append("no_contact")
    return bad, "", p


def allowed(url):
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
    try:
        rules = urllib.robotparser.RobotFileParser()
        rules.parse(fetch(root + "/robots.txt", timeout=8)[1].splitlines())
        return rules.can_fetch("ShopfrontScout", url)
    except Exception:
        return True


def mailto(page):
    for h in page.links:
        if h.lower().startswith("mailto:"):
            m = re.match(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", urllib.parse.unquote(h[7:]).strip())
            if m:
                return m.group(0)
    return ""


def likely_sites(name, city):
    """Web addresses a business would probably use: circlecdental.com."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’.]", "", name.lower().replace("&", " and ")))
    core = [w for w in words if w not in ("inc", "llc", "pllc", "ltd", "dds", "dmd", "the", "co")] or words
    town = re.sub(r"[^a-z]", "", city.split(",")[0].lower())
    bases = dict.fromkeys(["".join(words), "".join(core), "".join(w for w in core if w != "and")])
    tails = [""] + ([town] if town and town not in "".join(core) else [])
    return [f"{x}{t}.com" for x in bases for t in tails if 5 < len(x + t) < 45][:8]


def proves(raw, b):
    """The page must show this business's phone number, or its name and street address."""
    flat = re.sub(r"\D", "", html.unescape(re.sub(r"<[^>]+>", " ", raw)))
    tail = digits(b["phone"])
    if len(tail) >= 9 and (tail in flat or tail in re.sub(r"\D", "", raw)):
        return True
    low, street = " ".join(parse(raw).text).lower(), re.match(r"\d+ (?:[nsew]\.? )?\w+", b["address"].lower())
    return bool(street and street.group(0) in " ".join(low.split()) and b["name"].lower() in " ".join(low.split()))


def find_site(b, city):
    """Look for a website the listing left out. Returns "" unless the page proves it is theirs."""
    for host in likely_sites(b["name"], city):
        try:
            socket.getaddrinfo(host, 443)
        except OSError:
            continue
        for url in (f"https://{host}", f"http://{host}"):
            try:
                if allowed(url):
                    final, raw, _ = fetch(url, timeout=8)
                    if proves(raw, b):
                        return final
                break
            except Exception:
                continue
    return ""


def unrelated(url, final, raw, b):
    """True when the address forwards to another site that never mentions the business."""
    if domain(final) == domain(url) or proves(raw, b):
        return False
    common = {"the", "and", "salon", "spa", "nails", "nail", "hair", "dental", "dentistry", "plumbing", "service", "services", "family", "inc", "llc", "co"}
    words = [w for w in re.findall(r"[a-z]{3,}", b["name"].lower()) if w not in common]
    text = (parse(raw).title + " " + " ".join(parse(raw).text) + " " + domain(final)).lower()
    return not any(w in text for w in words) if words else b["name"].lower() not in text


def check_site(b):
    url = b["url"]
    if on_site(url, ("business.site",)):  # Google closed these free sites in 2024
        return ["dead"], "This was a free Google site, now closed. Search the name for a newer one", ""
    if on_site(url, NOT_OWN_SITE):
        return ["social_only"], "Search the name first: there may be a separate website", ""
    if not allowed(url):
        return None, "Site asks automated tools to stay away. Look at it yourself", ""
    root = "{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(url))
    page, error = None, None
    for attempt in dict.fromkeys([url, root, root.replace("http://", "https://")]):
        try:
            page = fetch(attempt)
            break
        except urllib.error.HTTPError as e:
            if e.code not in (404, 410) and e.code < 500:
                return None, f"Site blocked the automatic check (code {e.code}). Look at it yourself", ""
            error = e
        except Exception as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLCertVerificationError):
                if reason.verify_code not in (10, 18, 62):  # expired, self-signed, wrong name; browsers often accept the rest
                    return None, "Security certificate could not be checked. Look at it yourself", ""
                return ["bad_cert"], "Open the site to confirm the browser warning", ""
            error = reason
    if not page:
        # Timeouts and server errors are often temporary or bot blocking, so only trust clear failures.
        if isinstance(error, socket.gaierror) or getattr(error, "code", 0) in (404, 410):
            return ["dead"], "Open the site and search the name: the business may have a newer address", ""
        return None, "Site did not answer the automatic check. Look at it yourself", ""
    final, raw, secs = page
    b["page"] = (final, raw)
    if on_site(final, NOT_OWN_SITE):
        return ["social_only"], "", ""
    if unrelated(url, final, raw, b):
        return ["hijacked"], f"Open the address to confirm. It went to {domain(final)}", ""
    icon_ok = True
    if "icon" not in raw.lower():
        try:
            fetch(urllib.parse.urljoin(final, "/favicon.ico"), timeout=8)
        except urllib.error.HTTPError as e:
            icon_ok = e.code != 404
        except Exception:
            pass
    codes, note, parsed = inspect(raw, final, secs, icon_ok)
    if codes and "no_https" in codes:  # the site may support https without redirecting to it
        try:
            fetch(final.replace("http://", "https://", 1), timeout=10)
            codes.remove("no_https")
        except Exception:
            pass
    email = mailto(parsed)
    if not email and not b["email"]:
        link = next((h for h in parsed.links if "contact" in h.lower()), "")
        full = urllib.parse.urljoin(final, link)
        if link and domain(full) == domain(final) and full.startswith("http") and allowed(full):
            try:
                email = mailto(Page(fetch(full, timeout=10)[1]))
            except Exception:
                pass
    return codes, note, email


def rank(codes):
    points = Counter()
    for c in codes:
        points[CHECKS[c][0]] += CHECKS[c][1]
    return min(100, sum(points.values())), [s for s, _ in points.most_common()]


def signature(sender):
    """Only the sender details that have really been filled in; never placeholder text."""
    v = {k: x.strip() for k, x in sender.items() if x.strip() and "[" not in x}
    return "\n".join(x for x in (v.get("name"), " | ".join(filter(None, (v.get("business"), v.get("phone")))), v.get("address")) if x)
