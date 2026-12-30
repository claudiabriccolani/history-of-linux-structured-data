"""Convert the TEI encoding of "History of Linux" into an RDF dataset.

Reads tei/history_of_linux.xml and writes rdf/dataset.ttl (Turtle) and
rdf/dataset.rdf (RDF/XML). Nothing about the entities is written here:
they all come from the TEI file.

- Entities: the article described in sourceDesc, the standOff lists
  (persons, organisations, places, software, documents, events) and the
  taxonomy in the header (concepts).
- Entity URIs: BASE + category + "/" + name, where name is the xml:id
  without the "c_" prefix and with hyphens instead of underscores.
- Relations: each <relation> becomes one triple, with @active as
  subject, @ref as predicate and @passive as object.
- idno type="Wikidata", "VIAF", "GeoNames" or "LCSH" becomes owl:sameAs,
  or skos:exactMatch for concepts.

Usage (from the repository root):
    python scripts/tei2rdf.py
"""

import re
from pathlib import Path

from lxml import etree
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCAT, DCTERMS, FOAF, OWL, PROV, RDF, RDFS, SKOS, XSD

ROOT = Path(__file__).resolve().parent.parent
TEI_FILE = ROOT / "tei" / "history_of_linux.xml"
TTL_FILE = ROOT / "rdf" / "dataset.ttl"
RDF_FILE = ROOT / "rdf" / "dataset.rdf"

BASE = "https://claudiabriccolani.github.io/history-of-linux-structured-data/"

NS = {"tei": "http://www.tei-c.org/ns/1.0"}
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"

SCHEMA = Namespace("https://schema.org/")
FABIO = Namespace("http://purl.org/spar/fabio/")
CITO = Namespace("http://purl.org/spar/cito/")
SIOC = Namespace("http://rdfs.org/sioc/ns#")
EDM = Namespace("http://www.europeana.eu/schemas/edm/")
HOL = Namespace(BASE + "ontology#")

AUTHORITIES = ("Wikidata", "VIAF", "GeoNames", "LCSH")

CATEGORIES = ["article", "person", "organization", "place", "software", "document", "event", "concept"]

DOCUMENT_CLASSES = {
    "licence": DCTERMS.LicenseDocument,
    "book": FABIO.Book,
    "post": SIOC.Post,
    "releaseNotes": FABIO.Expression,
}


def text(element):
    """Text content of an element, with whitespace normalised."""
    return " ".join("".join(element.itertext()).split())


def date_literal(value):
    if re.fullmatch(r"\d{4}", value):
        return Literal(value, datatype=XSD.gYear)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return Literal(value, datatype=XSD.date)
    raise ValueError(f"Unsupported date: {value}")


def authority_uri(idno):
    # Wikidata's own RDF uses http:// concept URIs, so owl:sameAs only
    # connects to its data in that form.
    value = text(idno)
    return URIRef(value.replace("https://www.wikidata.org/", "http://www.wikidata.org/"))


class Converter:
    def __init__(self, tei):
        self.tei = tei
        self.graph = Graph()
        self.uris = {}  # xml:id -> entity URI
        for prefix, namespace in [
            ("schema", SCHEMA), ("fabio", FABIO), ("cito", CITO), ("sioc", SIOC),
            ("edm", EDM), ("hol", HOL), ("foaf", FOAF), ("dcterms", DCTERMS),
            ("skos", SKOS), ("prov", PROV), ("owl", OWL), ("dcat", DCAT),
        ]:
            self.graph.bind(prefix, namespace, override=True)
        # One prefix per category keeps the Turtle readable: person:torvalds
        for category in CATEGORIES:
            self.graph.bind(category, Namespace(f"{BASE}{category}/"))

    def find(self, path, element=None):
        return (self.tei if element is None else element).find(path, NS)

    def findall(self, path):
        return self.tei.iterfind(path, NS)

    def add(self, *triple):
        self.graph.add(triple)

    def entity(self, category, element, rdf_class, match=OWL.sameAs):
        xml_id = element.get(XML_ID)
        name = xml_id.removeprefix("c_").replace("_", "-")
        uri = URIRef(f"{BASE}{category}/{name}")
        self.uris[xml_id] = uri
        self.add(uri, RDF.type, rdf_class)
        for idno in element.iterfind(".//tei:idno", NS):
            # An idno belongs to the nearest element with an xml:id: the
            # taxonomy must not take the identifiers of its categories.
            owner = next(a for a in idno.iterancestors() if a.get(XML_ID))
            if idno.get("type") in AUTHORITIES and owner is element:
                self.add(uri, match, authority_uri(idno))
        return uri

    def add_date(self, uri, element):
        date = self.find("tei:date", element)
        if date is not None:
            self.add(uri, DCTERMS.date, date_literal(date.get("when")))

    def convert(self):
        self.add_article()
        self.add_people()
        self.add_organizations()
        self.add_places()
        self.add_software()
        self.add_documents()
        self.add_events()
        self.add_concepts()
        self.add_relations()
        self.add_dataset()
        return self.graph

    def add_article(self):
        bibl = self.find(".//tei:sourceDesc/tei:bibl[@type='article']")
        uri = self.entity("article", bibl, FABIO.WikipediaEntry)
        self.add(uri, DCTERMS.title, Literal(text(self.find("tei:title", bibl))))
        modified = self.find("tei:date[@type='lastEdited']", bibl)
        self.add(uri, DCTERMS.modified, date_literal(modified.get("when")))
        self.add(uri, RDFS.seeAlso, URIRef(self.find("tei:ptr", bibl).get("target")))

    def add_people(self):
        for person in self.findall(".//tei:standOff/tei:listPerson/tei:person"):
            uri = self.entity("person", person, FOAF.Person)
            self.add(uri, FOAF.name, Literal(text(self.find("tei:persName", person))))
            birth = self.find("tei:birth", person)
            if birth is not None:
                self.add(uri, SCHEMA.birthDate, date_literal(birth.get("when")))

    def add_organizations(self):
        for org in self.findall(".//tei:standOff/tei:listOrg/tei:org"):
            name = Literal(text(self.find("tei:orgName", org)))
            if org.get("type") == "university":
                uri = self.entity("organization", org, SCHEMA.CollegeOrUniversity)
                self.add(uri, SCHEMA.name, name)
            else:
                uri = self.entity("organization", org, FOAF.Organization)
                self.add(uri, FOAF.name, name)

    def add_places(self):
        for place in self.findall(".//tei:standOff/tei:listPlace/tei:place"):
            uri = self.entity("place", place, SCHEMA.Place)
            self.add(uri, SCHEMA.name, Literal(text(self.find("tei:placeName", place))))

    def add_software(self):
        for obj in self.findall(".//tei:standOff/tei:listObject/tei:object[@type='software']"):
            uri = self.entity("software", obj, FABIO.ComputerProgram)
            self.add(uri, DCTERMS.title, Literal(text(self.find(".//tei:objectName", obj))))
            note = self.find("tei:note", obj)
            if note is not None:
                self.add(uri, DCTERMS.description, Literal(text(note), lang="en"))

    def add_documents(self):
        for bibl in self.findall(".//tei:standOff/tei:listBibl/tei:bibl"):
            uri = self.entity("document", bibl, DOCUMENT_CLASSES[bibl.get("type")])
            self.add(uri, DCTERMS.title, Literal(text(self.find("tei:title", bibl))))
            self.add_date(uri, bibl)
            isbn = self.find("tei:idno[@type='ISBN']", bibl)
            if isbn is not None:
                self.add(uri, SCHEMA.isbn, Literal(text(isbn)))
            posted_in = self.find("tei:note[@type='publishedIn']", bibl)
            if posted_in is not None:
                self.add(uri, HOL.postedIn, Literal(text(posted_in)))
            # The pointer leads to the numbered reference in the HTML edition
            ptr = self.find("tei:ptr", bibl)
            if ptr is not None:
                self.add(uri, RDFS.seeAlso, URIRef(BASE + "html/history_of_linux.html" + ptr.get("target")))

    def add_events(self):
        for event in self.findall(".//tei:standOff/tei:listEvent/tei:event"):
            uri = self.entity("event", event, EDM.Event)
            self.add(uri, DCTERMS.title, Literal(text(self.find("tei:label", event))))
            self.add(uri, DCTERMS.date, date_literal(event.get("from")))
            desc = self.find("tei:desc", event)
            if desc is not None:
                self.add(uri, DCTERMS.description, Literal(text(desc), lang="en"))

    def add_concepts(self):
        taxonomy = self.find(".//tei:classDecl/tei:taxonomy")
        scheme = self.entity("concept", taxonomy, SKOS.ConceptScheme)
        for category in taxonomy.iterfind("tei:category", NS):
            # A concept is not the same resource as a Wikidata item or an
            # LCSH heading, only an equivalent one: skos:exactMatch.
            uri = self.entity("concept", category, SKOS.Concept, match=SKOS.exactMatch)
            self.add(uri, SKOS.inScheme, scheme)
            cat_desc = self.find("tei:catDesc", category)
            term = self.find("tei:term", cat_desc)
            # catDesc reads "<term>Label</term>: definition <idno>...</idno>";
            # the identifiers are not part of the definition.
            description = " ".join("".join(cat_desc.xpath(
                "text() | *[not(self::tei:idno)]//text()", namespaces=NS)).split())
            definition = description.removeprefix(text(term)).lstrip(": ")
            self.add(uri, SKOS.prefLabel, Literal(text(term), lang="en"))
            self.add(uri, SKOS.definition, Literal(definition, lang="en"))

    def add_relations(self):
        for relation in self.findall(".//tei:standOff/tei:listRelation/tei:relation"):
            subject = self.uris[relation.get("active").removeprefix("#")]
            obj = self.uris[relation.get("passive").removeprefix("#")]
            self.add(subject, URIRef(relation.get("ref")), obj)

    def add_dataset(self):
        file_desc = self.find("tei:teiHeader/tei:fileDesc")
        article = self.find(".//tei:sourceDesc/tei:bibl[@type='article']")
        licence = self.find(".//tei:publicationStmt/tei:availability/tei:licence")
        issued = self.find("tei:publicationStmt/tei:date", file_desc)

        dataset = URIRef(BASE + "dataset")
        creator = BNode()
        self.add(dataset, RDF.type, DCAT.Dataset)
        self.add(dataset, DCTERMS.title,
                 Literal(f"{text(self.find('tei:title', article))}: RDF dataset", lang="en"))
        self.add(dataset, DCTERMS.creator, creator)
        self.add(creator, RDF.type, FOAF.Person)
        self.add(creator, FOAF.name, Literal(text(self.find(".//tei:respStmt/tei:name", file_desc))))
        self.add(dataset, DCTERMS.license, URIRef(licence.get("target")))
        self.add(dataset, DCTERMS.source, URIRef(self.find("tei:ptr", article).get("target")))
        self.add(dataset, DCTERMS.source, URIRef(BASE + "tei/history_of_linux.xml"))
        self.add(dataset, DCTERMS.issued, date_literal(issued.get("when")))
        self.add(dataset, DCTERMS.conformsTo, URIRef(BASE + "ontology"))


def main():
    graph = Converter(etree.parse(str(TEI_FILE)).getroot()).convert()
    graph.serialize(TTL_FILE, format="turtle", encoding="utf-8")
    graph.serialize(RDF_FILE, format="xml", encoding="utf-8")
    print(f"Wrote {len(graph)} triples to {TTL_FILE.relative_to(ROOT)} and {RDF_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
