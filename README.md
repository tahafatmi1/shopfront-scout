<img src=".claude-plugin/icon.png" width="96" alt="">

# Shopfront Scout

A Claude plugin that finds small businesses whose websites have a clear problem and writes a specific pitch for each one. It is made for people who sell websites, SEO, branding or marketing.

Ask Claude something like:

> Find me 25 roofers in Denver, Colorado with bad websites

> Look for tattoo studios in Boise, Idaho that need a better website. I sell web design and SEO.

> Find the next 20 dentists in Raleigh, North Carolina, then sign my emails as Ana Diaz, Diaz Web

You get a spreadsheet with the contact details, what's wrong with each site, an email, a short message and a call opener. It never contacts anyone.

## Install

In Claude Code:

```
/plugin marketplace add tahafatmi1/shopfront-scout
/plugin install shopfront-scout@sidestreet-tools
```

From the ZIP file, for one session: `claude --plugin-dir shopfront-scout.zip`

You need Python 3.11 or later. Chrome or Edge is recommended. Claude's own website limits which sites code can open, so use Claude Code on your computer.

## What it does

- Gets business listings from Overture Maps, once per area every 30 days.
- Opens each business's website and respects `robots.txt`.
- Looks for problems such as no phone layout, no secure connection, a certificate warning, an old footer date, or missing search details.
- Opens each finding again in Chrome or Edge and drops any that don't match.
- Saves everything in a `leads` folder where you run it. The plugin has no server and collects nothing.

Requests go to Overture Maps, OpenStreetMap's place search, Google's public DNS and the businesses' own websites. See [PRIVACY.md](PRIVACY.md).

## Before you contact anyone

Open the site and confirm the problem. Add your name and postal address. Send in small numbers, and follow the email, call and text rules where you and the business are.

## If something goes wrong

- **The map service did not answer:** try again later, or give Claude the area as `south,west,north,east`.
- **Every site "could not check":** your network is blocking the sites. Run it in Claude Code on your own computer.
- **It says to close leads.xlsx:** the file is open in Excel.

For anything else, open an issue on this project's GitHub page.

## Credits

Business data: [Overture Maps Foundation](https://overturemaps.org). Place search: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

MIT license. Made by Sidestreet Tools. Not affiliated with Anthropic, Overture Maps or OpenStreetMap.
