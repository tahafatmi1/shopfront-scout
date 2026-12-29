---
name: find-leads
description: Find local small businesses with website problems and prepare a specific pitch for each. Use when the user wants leads, prospects or potential clients for web design, SEO, branding or marketing services, or asks for businesses in a city with bad, old, broken or insecure websites.
---

# Find leads

`scripts/find_leads.py` searches open business listings, opens each website, keeps the ones with a real problem and a way to contact the owner, and saves them with a pitch in `leads/leads.xlsx`.

## Steps

1. **Work out the search.** You need a niche and a city with its state or country. Ask only if one is missing. Default to 25 leads.
2. **Set up once.** The script needs Python 3.11 or later and the `overturemaps` package. In the user's working folder:
   `python3 -m venv .leads-env && .leads-env/bin/python -m pip install -q overturemaps==2.2.0`
   On Windows, use `py -m venv` and `.leads-env\Scripts\python`. Chrome or Edge is optional but makes the results more reliable.
3. **Run it** from the user's working folder, so the leads are saved there and not inside the plugin:
   `.leads-env/bin/python "${CLAUDE_SKILL_DIR}/scripts/find_leads.py" --niche roofers --city "Denver, Colorado" --target 25`
   Allow 2 to 10 minutes. Run it in the background if you can.
4. **Report** how many leads are ready, how many need checking first, and where the file is. Show the best three with the problem found. Give the numbers the script printed, and never add leads or problems it did not find.

## Options

- `--list` shows the built-in niches. Repeat `--niche` to search several.
- For any other niche, use an Overture Maps category: `--category tattoo_and_piercing --label "tattoo studios" --customers bookings`. If it finds nothing, the category name is probably wrong.
- `--offer "websites and SEO"` sets what the user sells. It completes "We handle ... for small businesses". Set it before the first search if the default (websites, branding, graphics, SEO and marketing) doesn't fit.
- `--name`, `--business`, `--phone` and `--address` sign the emails, including saved ones still marked New.
- Run the same search again for the next batch. Sites already checked are skipped, and the user's Status and Notes are kept.

## Rules

- Never send, submit or post anything on your own. If the user asks for help sending, prepare drafts for their approval, a few at a time.
- Before any email goes out, make sure "Still needed" says Nothing. Commercial email in the US needs a real postal address and an opt-out. Rules elsewhere can be stricter, so tell the user to check them.
- Never contact anyone with the status "Do not contact" or "Not interested".
- Read "Check before sending" to the user for any lead they are about to contact.
- Improve a pitch only with facts from the sheet or the business's own website. Don't overstate a problem.

## If it fails

- **Map service did not answer:** try later, or pass the area with `--box south,west,north,east`.
- **Every site "could not check":** the network is probably restricted, which is common in claude.ai's own sandbox. Say so and suggest running it in Claude Code on the user's computer.
- **Close leads.xlsx:** the file is open in Excel.
