"""Find small businesses whose websites have a clear problem, and write a specific pitch for each.

    python find_leads.py --list
    python find_leads.py --niche roofers --city "Denver, Colorado" --target 25
    python find_leads.py --category tattoo_and_piercing --label "tattoo studios" --customers bookings --city "Boise, Idaho"
    python find_leads.py --offer "websites and SEO" --name "Ana Diaz" --business "Diaz Web" --phone "(208) 555-0100" --address "1 Main St, Boise, ID 83702"

Leads are saved in leads.xlsx inside --folder. Status and Notes typed there are kept, no website is
checked twice, and nothing is ever sent to anyone.
"""
import argparse, json, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import browser
import pitches
import sheet
import sites

HEADERS = [c for c, _ in sheet.COLS]
DEFAULTS = {"offer": "websites, branding, graphics, SEO and marketing", "sender": {"name": "", "business": "", "phone": "", "address": ""}, "places": {}}
NOTES = ["Before you send",
         "Work down the Send order column: 1 is a serious problem with an email address, 2 is a good lead, and 3 needs checking first because the site is dead or a placeholder.",
         "Read Check before sending on every row. Websites change, so open the site yourself just before you contact anyone.",
         "Commercial email usually needs your real postal address and a way to opt out. Every email already has the opt-out line. Set Status to Do not contact for anyone who asks you to stop.",
         "Send individually and in small numbers. Rules on cold email, calls and texts differ by country, so check the ones that apply to you.",
         "Business data: Overture Maps Foundation (overturemaps.org). Place search: OpenStreetMap contributors."]


def load(path):
    if not path.exists():
        return []
    try:
        head, *rows = sheet.read_sheet(path)
        with open(path, "r+b"):
            pass
    except PermissionError:
        sys.exit(f"Close {path.name} in Excel first, then run this again.")
    if head != HEADERS:
        sys.exit(f"The column headings in {path} were changed, so nothing was touched. Restore them, or use another --folder.")
    return [r for r in rows if r[-1]]


def save(path, rows):
    rows.sort(key=lambda r: (r[0], not r[5], r[1].lower()))
    new = path.with_name("leads-new.xlsx")
    sheet.write_xlsx(new, [HEADERS, *rows], NOTES)
    new.replace(path)  # a crash while writing can't damage the old file


def box_for(city, settings):
    if city not in settings["places"]:
        for wait in (5, 15, 30, 0):
            try:
                settings["places"][city] = sites.locate(city)[1]
                break
            except OSError as e:  # the map service is down or refusing; a wrong city name exits with its own message
                if not wait:
                    sys.exit(f"The map service did not answer ({e}). Try again later, or give the area yourself with --box south,west,north,east")
                time.sleep(wait)
    return settings["places"][city]


def search(places, niches, city, target, seen, known, mailed, settings, workers=32, limit=400):
    """Check candidates in small groups until there are enough good leads."""
    rows, why, checked = [], Counter(), 0
    good = lambda: sum(r[0][0] in "12" for r in rows)
    for key, niche in niches.items():
        todo = pitches.choose(places, niche["categories"], limit, city, seen, known)
        todo = list({sites.domain(b["url"]): b for b in reversed(todo)}.values())[::-1]
        print(f"{niche['label'].capitalize()}: {len(todo)} new businesses with a website to check", flush=True)
        for i in range(0, len(todo), workers):
            if good() >= target:
                return rows, why, checked
            group = todo[i:i + workers]
            with ThreadPoolExecutor(workers) as pool:
                results = list(pool.map(pitches.check, group))
            for b, res in zip(group, results):
                checked += 1
                seen.add(sites.domain(b["url"]))
                if isinstance(res, str):
                    why[res] += 1
                    continue
                k = sites.keys(res["name"], res["phone"], res["url"], res["address"])
                if k & known or res["email"] and res["email"] in mailed:
                    why["duplicate"] += 1
                    continue
                row = pitches.to_row(res, key, niche, settings["sender"], settings["offer"])
                if any(sheet.PLACEHOLDER.search(row[i]) for i in (11, 12, 13, 14)):
                    why["odd text"] += 1
                    continue
                known |= k
                mailed.add(res["email"])
                rows.append(row)
    return rows, why, checked


def confirm(rows, workers=4):
    """Drop leads whose pitch does not match what real visitors see."""
    if not browser.browser():
        print("Chrome or Edge was not found, so pitches were not double-checked in a browser. Open each site before sending.")
        for r in rows:
            r[10] = "Not checked in a browser, so confirm the problem yourself."
        return rows
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(browser.check, rows))
    keep = []
    for r, res in zip(rows, results):
        if res == "not opened":
            r[10] = browser.BY_HAND
        if res in ("ok", "skip", "not opened"):
            keep.append(r)
    print("Browser check: " + (", ".join(f"{n} {k}" for k, n in Counter(results).most_common()) or "nothing to check"))
    return keep


def sign(rows, settings):
    """Put new sender details into emails that have not been sent yet."""
    end = f"\n\n{pitches.OPT_OUT}"
    need = pitches.missing(settings["sender"])
    for r in rows:
        body, mark, _ = r[12].rpartition("\n\nThank you")
        if r[2] == "New" and mark and r[12].endswith(end):
            name = sites.signature(settings["sender"])
            r[12] = body + "\n\nThank you" + (f",\n{name}" if name else ".") + end
            r[15] = "Add " + ", ".join(need) if need else "Nothing"


def main():
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(encoding="utf-8", errors="replace")
    known_niches = json.loads((Path(__file__).parent / "niches.json").read_text(encoding="utf-8"))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="show the built-in niches")
    ap.add_argument("--niche", action="append", default=[], help="a built-in niche; repeat for several")
    ap.add_argument("--category", action="append", help="any Overture Maps place category; repeat for several")
    ap.add_argument("--label", help="plural name for --category businesses, such as 'tattoo studios'")
    ap.add_argument("--customers", default="customers", help="what those businesses want more of, such as bookings or calls")
    ap.add_argument("--city", help="city and state or country")
    ap.add_argument("--box", help="search this area instead of looking the city up: south,west,north,east")
    ap.add_argument("--target", type=int, default=25, help="leads ready to pitch to look for (default 25)")
    ap.add_argument("--folder", type=Path, default=Path("leads"), help="where leads are kept (default ./leads)")
    ap.add_argument("--offer", help="what you sell, completing 'We handle ... for small businesses'; used in new pitches")
    for k in DEFAULTS["sender"]:
        ap.add_argument(f"--{k}", help=f"your {k}, for signing emails")
    a = ap.parse_args()
    if a.list:
        return print("\n".join(f"{k}: {n['label']}" for k, n in known_niches.items()))
    if bad := [n for n in a.niche if n not in known_niches]:
        ap.error(f"unknown niche {', '.join(bad)}. Use --list, or --category with --label")
    if a.category and not a.label:
        ap.error("--category needs --label")
    if (a.niche or a.category) and not a.city:
        ap.error("give a --city")

    a.folder.mkdir(parents=True, exist_ok=True)
    path, setup, seen_file = a.folder / "leads.xlsx", a.folder / "settings.json", a.folder / "checked-sites.txt"
    settings = {**json.loads(json.dumps(DEFAULTS)), **(json.loads(setup.read_text(encoding="utf-8")) if setup.exists() else {})}
    rows = load(path)
    given = {k: getattr(a, k).strip() for k in DEFAULTS["sender"] if getattr(a, k) is not None}
    if a.offer:
        settings["offer"] = a.offer.strip()
    keep_settings = lambda: setup.write_text(json.dumps(settings, indent=1, ensure_ascii=False), encoding="utf-8")
    if given:
        settings["sender"].update(given)
        sign(rows, settings)
        save(path, rows)
        print("Your details were added to every email with the status New")
    keep_settings()
    if not a.niche and not a.category:
        return None if given or a.offer else ap.error("give a --niche or --category, or use --list")

    niches = {n: known_niches[n] for n in a.niche}
    if a.category:
        niches[a.label] = {"label": a.label, "customers": a.customers, "categories": a.category}
    box = a.box or box_for(a.city, settings)
    keep_settings()
    try:
        places = sites.overture(box, a.folder)
    except ImportError:
        sys.exit("The overturemaps package is missing. Install it with: python -m pip install overturemaps==2.2.0")
    except Exception as e:
        sys.exit(f"The business listings could not be downloaded ({str(e)[:200]}). Check the internet connection, or try again later.")
    seen = set(seen_file.read_text(encoding="utf-8").split()) if seen_file.exists() else set()
    known = set().union(*(sites.keys(r[1], r[6], r[16], r[17]) for r in rows))
    new, why, checked = search(places, niches, a.city, a.target, seen, known, {r[5] for r in rows if r[5]}, settings)
    new = confirm(new)
    save(path, load(path) + new)  # read again: the file may have been edited while this ran
    seen_file.write_text("\n".join(sorted(seen)), encoding="utf-8")
    levels = Counter(r[0] for r in new)
    print(f"\nChecked {checked} websites and added {len(new)} leads, {sum(r[0][0] in '12' for r in new)} ready to pitch: " + (", ".join(f"{n} x {k}" for k, n in sorted(levels.items())) or "none"))
    print("Not used: " + (", ".join(f"{n} {k}" for k, n in why.most_common()) or "none"))
    print(f"Saved to {path.resolve()}, {len(rows) + len(new)} leads in total")


if __name__ == "__main__":
    main()
