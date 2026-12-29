"""Offline tests: python tests/test_scout.py"""
import json, sys, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent / "../skills/find-leads/scripts"))
import browser, find_leads as fl, pitches, sheet, sites

GOOD = "<html><head><title>{0} in Denver</title><meta name=viewport content=x><meta name=description content=y></head><body><h1>{0}</h1><p>" + "Quality work. " * 40 + "(303) 555-01{1}</p><a href='mailto:info@{2}'>Mail</a></body></html>"
def place(i, name, host, phone=None):
    return {"id": str(i), "name": name, "cats": ["roofing"], "status": "open", "confidence": .9, "lat": 1, "lon": 2, "brand": False, "address": f"{i} Oak St, Denver, 80202",
            "websites": [f"https://{host}"], "socials": [], "emails": [], "phones": [phone or f"+130355501{i:02}"]}
PLACES = [place(1, "Zephyr Roofing", "zephyr.com"), place(2, "Quokka Roofing", "quokka.com")]
PAGES = {"zephyr.com": GOOD.format("Zephyr Roofing", "01", "zephyr.com").replace("<meta name=viewport content=x>", ""), "quokka.com": GOOD.format("Quokka Roofing", "02", "quokka.com")}

def fetch(url, *a, **k):
    if url.endswith("robots.txt"): return url, "", 0
    return url, PAGES[sites.domain(url)], 0

class T(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.dir = Path(t.name) / "leads"
        for obj, name, val in ((sites, "fetch", fetch), (sites, "overture", lambda b, f: PLACES), (sites, "locate", lambda c: (c, "1,2,3,4")),
                               (pitches, "phone_ready", lambda u: False), (pitches, "takes_mail", lambda e: True), (browser, "browser", lambda: "")):
            p = mock.patch.object(obj, name, val); p.start(); self.addCleanup(p.stop)
    def run_it(self, *args):
        with mock.patch.object(sys, "argv", ["x", "--folder", str(self.dir), *args]), mock.patch("builtins.print"): fl.main()
        return sheet.read_sheet(self.dir / "leads.xlsx")
    def test_search_sign_and_repeat(self):
        rows = self.run_it("--niche", "roofers", "--city", "Denver, Colorado", "--offer", "websites and SEO")
        self.assertEqual([r[1] for r in rows[1:]], ["Zephyr Roofing"])  # the good website is not a lead
        self.assertIn("We handle websites and SEO for", rows[1][12]); self.assertEqual(rows[1][5:7], ["info@zephyr.com", "(303) 555-0101"])
        rows[1][3] = "Called Tuesday"; sheet.write_xlsx(self.dir / "leads.xlsx", rows, fl.NOTES)
        rows = self.run_it("--niche", "roofers", "--city", "Denver, Colorado")
        self.assertEqual((len(rows), rows[1][3]), (2, "Called Tuesday"))
        full = ("--name", "Ana Diaz", "--business", "Diaz Web", "--phone", "555", "--address", "1 Main St")
        for _ in 1, 2: rows = self.run_it(*full)
        self.assertEqual(rows[1][12].count("Ana Diaz\nDiaz Web | 555\n1 Main St"), 1); self.assertEqual(rows[1][15], "Nothing"); self.assertTrue(rows[1][12].endswith(pitches.OPT_OUT))
    def test_sent_emails_are_not_changed(self):
        rows = self.run_it("--niche", "roofers", "--city", "Denver, Colorado"); rows[1][2] = "Sent"
        sheet.write_xlsx(self.dir / "leads.xlsx", rows, fl.NOTES); self.assertNotIn("Ana", self.run_it("--name", "Ana")[1][12])
    def test_changed_headings_stop_the_run(self):
        rows = self.run_it("--niche", "roofers", "--city", "Denver, Colorado"); rows[0][2] = "Stage"
        sheet.write_xlsx(self.dir / "leads.xlsx", rows, fl.NOTES); self.assertRaises(SystemExit, self.run_it, "--name", "Ana")
    def test_wrong_pitches_are_dropped(self):
        page = PAGES["quokka.com"] + " " * 2000
        with mock.patch.object(browser, "browser", lambda: "chrome"), mock.patch.object(browser, "render", lambda u: (page, "")):
            self.assertEqual(len(self.run_it("--niche", "roofers", "--city", "Denver, Colorado")), 1)
    def test_map_outage_explains_the_way_out(self):
        with mock.patch.object(sites, "locate", side_effect=urllib.error.URLError("down")), mock.patch.object(fl.time, "sleep"):
            with self.assertRaisesRegex(SystemExit, "--box"): fl.box_for("X", {"places": {}})
    def test_phones(self):
        self.assertEqual([pitches.tidy_phone(x) for x in ("+13035550101", "+44 20 7946 0000", "12345")], ["(303) 555-0101", "+44 20 7946 0000", ""])
    def test_every_problem_makes_a_complete_pitch(self):
        for n in json.loads((Path(fl.__file__).parent / "niches.json").read_text()).values():
            for code in pitches.STRONG | {"no_title", "no_desc"}:
                b = {"id": "a", "name": "Zephyr", "city": "Denver, Colorado", "codes": [code], "email": "a@z.com", "phone": "", "level": "1 Send first", "final": "http://z.com", "address": "", "facts": {"site": "z.com", "went": "q.com", "year": 2016}}
                row = pitches.to_row(b, "x", n, {}, "websites")
                self.assertEqual(len(row), 21); [self.assertIsNone(sheet.PLACEHOLDER.search(row[i])) for i in (11, 12, 13, 14)]

if __name__ == "__main__": unittest.main()
