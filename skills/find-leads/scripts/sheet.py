"""Read and write the leads spreadsheet without needing Excel."""
import re, zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

COLS = [("Send order", 14), ("Business", 26), ("Status", 13), ("Notes", 24), ("Contact by", 16), ("Email address", 30), ("Phone", 16), ("What's wrong", 44),
        ("Lead with", 14), ("Also offer", 18), ("Check before sending", 36), ("Email subject", 34), ("Email text", 70), ("Short message", 46), ("Call opener", 46),
        ("Still needed", 26), ("Website", 34), ("Address", 34), ("Niche", 12), ("City", 16), ("Lead ID", 20)]
STATUSES = ["New", "Sent", "Replied", "Call booked", "Won", "Not interested", "Do not contact"]
PLACEHOLDER = re.compile(r"[\[\]{}]|\bYOUR [A-Z]{3}|\bTODO\b|\bTBD\b|\bXXX|\b[Ll]orem\b|\bNone\b|\bnan\b")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def col(i):
    return (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)


def read_sheet(path):
    """Rows of the first sheet as lists of text, including after Excel has re-saved it."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        rows = []
        for r in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(NS + "row"):
            row = {}
            for c in r.iter(NS + "c"):
                v = c.find(NS + "v")
                letters = re.match(r"[A-Z]+", c.get("r"))[0]
                n = 0
                for ch in letters:
                    n = n * 26 + ord(ch) - 64
                row[n - 1] = shared[int(v.text)] if c.get("t") == "s" else "".join(t.text or "" for t in c.iter(NS + "t")) if c.get("t") == "inlineStr" else (v.text or "") if v is not None else ""
            rows.append([row.get(i, "") for i in range(len(COLS))])
    return rows


def sheet_xml(rows, widths, heights, extra="", freeze=""):
    cells = []
    for y, row in enumerate(rows, 1):
        tds = "".join(f'<c r="{col(x)}{y}" s="{1 if y == 1 else 2}" t="inlineStr"><is><t xml:space="preserve">{escape(v)}</t></is></c>' if v else f'<c r="{col(x)}{y}" s="2"/>' for x, v in enumerate(row))
        cells.append(f'<row r="{y}" ht="{heights(y)}" customHeight="1">{tds}</row>')
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{NS[1:-1]}"><sheetViews><sheetView workbookViewId="0">{freeze}</sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(cells)}</sheetData>{extra}</worksheet>')


def write_xlsx(path, rows, notes):
    last = f"{col(len(COLS) - 1)}{len(rows)}"
    extra = f'<autoFilter ref="A1:{last}"/><dataValidations count="1"><dataValidation type="list" allowBlank="1" sqref="C2:C{len(rows)}"><formula1>"{",".join(STATUSES)}"</formula1></dataValidation></dataValidations>'
    freeze = '<pane xSplit="2" ySplit="1" topLeftCell="C2" activePane="bottomRight" state="frozen"/>'
    rel, pkg = "http://schemas.openxmlformats.org/officeDocument/2006/relationships", "http://schemas.openxmlformats.org/package/2006"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    parts = {
        "[Content_Types].xml": f'{head}<Types xmlns="{pkg}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               f'<Override PartName="/xl/workbook.xml" ContentType="{ct}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}worksheet+xml"/>'
                               f'<Override PartName="/xl/worksheets/sheet2.xml" ContentType="{ct}worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="{ct}styles+xml"/></Types>',
        "_rels/.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{head}<workbook xmlns="{NS[1:-1]}" xmlns:r="{rel}"><sheets><sheet name="Leads" sheetId="1" r:id="rId1"/><sheet name="Before you send" sheetId="2" r:id="rId2"/></sheets>'
                           f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Leads!$A$1:${col(len(COLS) - 1)}${len(rows)}</definedName></definedNames></workbook>',
        "xl/_rels/workbook.xml.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{rel}/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": f'{head}<styleSheet xmlns="{NS[1:-1]}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
                         '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0B5F4A"/></patternFill></fill></fills>'
                         '<borders count="2"><border/><border><left/><right/><top/><bottom style="thin"><color rgb="FFD8DDD6"/></bottom><diagonal/></border></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
                         '<cellXfs count="3"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf><xf borderId="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": sheet_xml(rows, [w for _, w in COLS], lambda y: 32 if y == 1 else 330, extra, freeze),
        "xl/worksheets/sheet2.xml": sheet_xml([[n] for n in notes], [110], lambda y: 26 if y == 1 else 48),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, xml)
