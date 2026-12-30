"""Check the outputs of the "History of Linux" project.

1. Both scripts (tei2html.py, tei2rdf.py) run without errors.
2. The text of the HTML edition matches the TEI body and back. Text the
   stylesheet generates itself (class="gen") is left out of the comparison.
3. rdf/dataset.ttl and rdf/dataset.rdf parse, hold the same graph, and
   contain one triple for every <relation> of the TEI. No authority
   identifier ends up inside a literal (for example skos:definition).
   Nothing in SKOS has owl:sameAs, and each Wikidata, VIAF, GeoNames or
   LCSH idno gives exactly one link, with no other links in the dataset.
4. No placeholder text is left in the repository.
5. No internal link or image of index.html or the HTML edition is broken.
6. The entity table and the counts in index.html match the files.

With --stats it only prints the counts used in the report.

Usage (from the repository root):
    python scripts/check.py [--stats]
"""

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lxml import etree, html
from rdflib import Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF, SKOS

ROOT = Path(__file__).resolve().parent.parent
TEI_FILE = ROOT / "tei" / "history_of_linux.xml"
HTML_FILE = ROOT / "html" / "history_of_linux.html"
REPORT_FILE = ROOT / "index.html"
TTL_FILE = ROOT / "rdf" / "dataset.ttl"
RDF_FILE = ROOT / "rdf" / "dataset.rdf"

BASE = "https://claudiabriccolani.github.io/history-of-linux-structured-data/"
NS = {"tei": "http://www.tei-c.org/ns/1.0"}
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"

AUTHORITIES = ("Wikidata", "VIAF", "GeoNames", "LCSH")

# Built in pieces so that this file does not match its own search
PLACEHOLDERS = ["example" + ".org", "[Your" + " name]", "TO" + "DO"]
SKIP_DIRS = {".git", ".venv", "__pycache__"}

TYPE_LABELS = {
    "person": "Person", "place": "Place", "object": "Software",
    "event": "Event", "category": "Concept",
}
DOCUMENT_LABELS = {
    "article": "Article", "licence": "Document (licence)", "book": "Document (book)",
    "post": "Document (post)", "releaseNotes": "Document (release notes)",
}

failures = []


def report(ok, message):
    print(("PASS  " if ok else "FAIL  ") + message)
    if not ok:
        failures.append(message)


def normalise(value):
    return " ".join(value.split())


def local(element):
    return etree.QName(element).localname


def html_text(element):
    """Text of an HTML element, without the parts marked class="gen"."""
    parts = []

    def walk(node):
        if "gen" not in (node.get("class") or "").split():
            parts.append(node.text or "")
            for child in node:
                walk(child)
        parts.append(node.tail or "")

    walk(element)
    parts.pop()  # the element's own tail is outside it
    return normalise("".join(parts))


# ---------- TEI data ----------

def tei_entities(tei):
    """(xml:id, name, type label, authority URLs) for every entity, in index order."""
    article = tei.find(".//tei:sourceDesc/tei:bibl[@type='article']", NS)
    elements = [article] + tei.xpath(
        "tei:standOff/tei:listPerson/tei:person | tei:standOff/tei:listOrg/tei:org"
        " | tei:standOff/tei:listPlace/tei:place | tei:standOff/tei:listObject/tei:object"
        " | tei:standOff/tei:listBibl/tei:bibl | tei:standOff/tei:listEvent/tei:event",
        namespaces=NS) + tei.xpath(".//tei:taxonomy/tei:category", namespaces=NS)
    entities = []
    for element in elements:
        name = element.xpath(
            "(tei:persName | tei:orgName | tei:placeName | tei:objectIdentifier/tei:objectName"
            " | tei:title | tei:label | tei:catDesc/tei:term)[1]", namespaces=NS)[0]
        tag = local(element)
        if tag == "bibl":
            label = DOCUMENT_LABELS[element.get("type")]
        elif tag == "org":
            label = "Organization (university)" if element.get("type") == "university" else "Organization"
        else:
            label = TYPE_LABELS[tag]
        ids = [normalise(i.text) for i in element.iterfind(".//tei:idno", NS)
               if i.get("type") in AUTHORITIES]
        entities.append((element.get(XML_ID), normalise("".join(name.itertext())), label, ids))
    return entities


def uri_name(xml_id):
    return xml_id.removeprefix("c_").replace("_", "-")


def stats(tei, graph):
    body = tei.find("tei:text/tei:body", NS)
    text = tei.find("tei:text", NS)
    entities = tei_entities(tei)
    mentions = Counter(e.get("ref") for e in text.iterfind(".//*[@ref]"))
    values = {
        "words": len("".join(body.itertext()).split()),
        "sections": len(body.findall("tei:div[@type='section']", NS)),
        "subsections": len(body.findall(".//tei:div[@type='subsection']", NS)),
        "paragraphs": len(body.findall(".//tei:p", NS)),
        "quotations": len(body.findall(".//tei:cit", NS)),
        "figures": len(body.findall(".//tei:figure", NS)),
        "dates": len(body.findall(".//tei:date", NS)),
        "references": len(tei.findall("tei:text/tei:back//tei:listBibl/tei:bibl", NS)),
        "citations": len(text.findall(".//tei:ref[@type='citation']", NS)),
        "entities": len(entities),
        "with-authority": sum(1 for e in entities if e[3]),
        "without-authority": sum(1 for e in entities if not e[3]),
        "mentions": sum(mentions.values()),
        "relations": len(tei.findall(".//tei:listRelation/tei:relation", NS)),
        "triples": len(graph),
        "sameas": len(list(graph.triples((None, OWL.sameAs, None)))),
        "exactmatch": len(list(graph.triples((None, SKOS.exactMatch, None)))),
    }
    for label, count in Counter(e[2].split(" (")[0] for e in entities).items():
        values["entities-" + label.lower()] = count
    for tag, count in Counter(local(e) for e in text.iterfind(".//*[@ref]")).items():
        values["mentions-" + tag] = count
    for ref, count in Counter(r.get("ref") for r in
                              tei.iterfind(".//tei:listRelation/tei:relation", NS)).items():
        values["prop-" + graph.namespace_manager.normalizeUri(URIRef(ref)).replace(":", "-")] = count
    values["mentions-by-id"] = {e[0]: mentions.get("#" + e[0], 0) for e in entities}
    return values


# ---------- Checks ----------

def check_scripts():
    for script in ("tei2html.py", "tei2rdf.py"):
        run = subprocess.run([sys.executable, f"scripts/{script}"], cwd=ROOT,
                             capture_output=True, text=True)
        output = (run.stdout + run.stderr).strip()
        report(run.returncode == 0, f"python scripts/{script}: {output}")


def check_text(tei, edition):
    pairs = [
        ("body", tei.find("tei:text/tei:body", NS), edition.get_element_by_id("text")),
        ("back", tei.find("tei:text/tei:back", NS), edition.get_element_by_id("references")),
    ]
    for part, tei_part, html_part in pairs:
        expected = normalise("".join(tei_part.itertext()))
        actual = html_text(html_part)
        ok = expected == actual
        detail = f"{len(expected.split())} words in the TEI, {len(actual.split())} in the HTML"
        if not ok:
            at = next((i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
                      min(len(expected), len(actual)))
            detail += f"; first difference: TEI {expected[at-30:at+30]!r} / HTML {actual[at-30:at+30]!r}"
        report(ok, f"Text of the TEI {part} and the HTML edition is identical ({detail})")
    items = edition.xpath("//ol[@class='references-list']/li")
    numbered = [li.get("id") for li in items] == [f"ref{n}" for n in range(1, len(items) + 1)]
    report(len(items) == 84 and numbered, f"{len(items)} numbered references, ids ref1 to ref{len(items)}")


def check_rdf(tei):
    turtle = Graph().parse(TTL_FILE, format="turtle")
    xml = Graph().parse(RDF_FILE, format="xml")
    report(True, f"{TTL_FILE.relative_to(ROOT)} parses: {len(turtle)} triples")
    report(isomorphic(turtle, xml), f"{RDF_FILE.relative_to(ROOT)} parses and holds the same graph")

    nodes = {n for n in turtle.all_nodes() if isinstance(n, URIRef) and n.startswith(BASE)}
    by_name = {}
    for node in nodes:
        match = re.fullmatch(re.escape(BASE) + r"(\w+)/([\w-]+)", str(node))
        if match:
            by_name.setdefault(match.group(2), []).append(node)
    relations = tei.findall(".//tei:listRelation/tei:relation", NS)
    missing = []
    for relation in relations:
        subject = by_name.get(uri_name(relation.get("active").lstrip("#")), [])
        obj = by_name.get(uri_name(relation.get("passive").lstrip("#")), [])
        if len(subject) != 1 or len(obj) != 1 or \
                (subject[0], URIRef(relation.get("ref")), obj[0]) not in turtle:
            missing.append(relation.get("name") + " " + relation.get("active") + " " + relation.get("passive"))
    report(not missing, f"All {len(relations)} TEI relations are triples in dataset.ttl"
           + (f"; missing: {missing}" if missing else ""))

    idnos = {normalise(i.text) for i in tei.iterfind(".//tei:idno", NS) if i.get("type") in AUTHORITIES}
    leaked = [f"{s} {p}" for s, p, o in turtle if isinstance(o, Literal) and any(v in o for v in idnos)]
    report(not leaked, f"No literal in dataset.ttl contains one of the {len(idnos)} authority identifiers"
           + (f"; found in: {leaked}" if leaked else ""))
    check_authority_links(tei, turtle)
    return turtle


def entity_uri(element):
    """URI of a TEI entity element, worked out here independently of tei2rdf.py."""
    tag = local(element)
    if tag == "bibl":
        category = "article" if element.get("type") == "article" else "document"
    else:
        category = {"person": "person", "org": "organization", "place": "place", "object": "software",
                    "event": "event", "category": "concept", "taxonomy": "concept"}[tag]
    return URIRef(f"{BASE}{category}/{uri_name(element.get(XML_ID))}")


def check_authority_links(tei, graph):
    # Nothing in SKOS (concept or concept scheme) may use owl:sameAs
    skos = {s for s, _, o in graph.triples((None, RDF.type, None)) if o in (SKOS.Concept, SKOS.ConceptScheme)}
    wrong = [f"{s.n3(graph.namespace_manager)} owl:sameAs {o}"
             for s, _, o in graph.triples((None, OWL.sameAs, None)) if s in skos]
    report(not wrong, "No skos:Concept or skos:ConceptScheme has owl:sameAs"
           + (f"; found: {wrong}" if wrong else ""))

    # Each authority idno gives exactly one link, from the entity it belongs to
    # (the nearest element with an xml:id), and the dataset has no other links
    expected = Counter()
    for idno in tei.iterfind(".//tei:idno", NS):
        if idno.get("type") not in AUTHORITIES:
            continue
        owner = next(a for a in idno.iterancestors() if a.get(XML_ID))
        predicate = SKOS.exactMatch if local(owner) == "category" else OWL.sameAs
        target = normalise(idno.text).replace("https://www.wikidata.org/", "http://www.wikidata.org/")
        expected[(entity_uri(owner), predicate, URIRef(target))] += 1
    actual = Counter(t for p in (OWL.sameAs, SKOS.exactMatch) for t in graph.triples((None, p, None)))
    nm = graph.namespace_manager
    problems = [f"missing {' '.join(x.n3(nm) for x in t)}" for t in expected if t not in actual]
    problems += [f"not from an idno: {' '.join(x.n3(nm) for x in t)}" for t in actual if t not in expected]
    problems += [f"idno repeated in the TEI: {t[2]}" for t, n in expected.items() if n > 1]
    report(not problems, f"Each of the {sum(expected.values())} authority idno elements gives exactly one link"
           f" (owl:sameAs or skos:exactMatch), and there are no others"
           + (f"; {problems}" if problems else ""))


def check_placeholders():
    hits = []
    for path in ROOT.rglob("*"):
        if path.is_dir() or SKIP_DIRS & set(path.relative_to(ROOT).parts):
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # images
        for word in PLACEHOLDERS:
            if word in content:
                hits.append(f"{path.relative_to(ROOT)}: {word}")
    report(not hits, "No placeholder left (" + ", ".join(PLACEHOLDERS) + ")"
           + (f"; found: {hits}" if hits else ""))


def check_links():
    pages = {}

    def ids(path):
        if path not in pages:
            pages[path] = set(html.parse(str(path)).getroot().xpath("//@id"))
        return pages[path]

    for page in (REPORT_FILE, HTML_FILE):
        broken, count = [], 0
        for element in html.parse(str(page)).getroot().xpath("//*[@href or @src]"):
            target = element.get("href") or element.get("src")
            parts = urlsplit(target)
            if parts.scheme or target.startswith("//"):
                continue  # external links are not checked
            count += 1
            path = (page.parent / unquote(parts.path)).resolve() if parts.path else page
            if not path.is_file():
                broken.append(target)
            elif parts.fragment and path.suffix == ".html" and parts.fragment not in ids(path):
                broken.append(target)
            elif element.tag == "img" and path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                broken.append(target + " (not a PNG)")
        report(not broken, f"{page.relative_to(ROOT)}: {count} internal links and images, none broken"
               + (f"; broken: {broken}" if broken else ""))


def check_report(tei, values):
    report_page = html.parse(str(REPORT_FILE)).getroot()
    problems = []
    rows = {tr.get("data-id"): tr for tr in report_page.xpath("//tr[@data-id]")}
    for xml_id, name, label, ids in tei_entities(tei):
        row = rows.pop(xml_id, None)
        if row is None:
            problems.append(f"no row for {xml_id}")
            continue
        cells = row.findall("td")
        found = (normalise(cells[0].text_content()), normalise(cells[1].text_content()),
                 [a.get("href") for a in cells[2].iter("a")], normalise(cells[3].text_content()))
        expected = (name, label, ids, str(values["mentions-by-id"][xml_id]))
        if found != expected:
            problems.append(f"{xml_id}: {found} != {expected}")
    problems += [f"row {xml_id} is not in the TEI" for xml_id in rows]
    report(not problems, f"Entity table in index.html matches the TEI ({len(tei_entities(tei))} entities)"
           + (f"; {problems}" if problems else ""))

    wrong = []
    cells = report_page.xpath("//*[@data-stat]")
    for cell in cells:
        key = cell.get("data-stat")
        if str(values.get(key)) != normalise(cell.text_content()):
            wrong.append(f"{key}: report {cell.text_content()!r}, files {values.get(key)!r}")
    report(cells and not wrong, f"{len(cells)} counts in index.html match the files"
           + (f"; {wrong}" if wrong else ""))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tei = etree.parse(str(TEI_FILE)).getroot()
    if "--stats" in sys.argv:
        values = stats(tei, Graph().parse(TTL_FILE, format="turtle"))
        for key, value in values.items():
            print(f"{key}: {value}")
        return
    check_scripts()
    edition = html.parse(str(HTML_FILE)).getroot()
    check_text(tei, edition)
    graph = check_rdf(tei)
    check_placeholders()
    check_links()
    check_report(tei, stats(tei, graph))
    without = [f"{name} ({label})" for _, name, label, ids in tei_entities(tei) if not ids]
    print(f"\nEntities without an authority identifier ({len(without)}): " + "; ".join(without))
    print(f"\n{len(failures)} check(s) failed" if failures else "\nAll checks passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
