# History of Linux: a LODLAM project

Project for the course **Information Science and Cultural Heritage**, a.y. 2025-2026.

**Author:** Claudia Briccolani

**Source:** [History of Linux](https://en.wikipedia.org/wiki/History_of_Linux), English Wikipedia (last edited 6 December 2026, retrieved 29 December 2026).

**Report:** <https://claudiabriccolani.github.io/history-of-linux-structured-data/> (GitHub Pages, from `index.html`)

The article is encoded in TEI P5, transformed into an HTML edition with XSLT, and into an RDF dataset with Python. Everything is released under CC BY-SA 4.0, like the source article.

## Repository structure

| Path | Content |
| --- | --- |
| `index.html` | Project report (GitHub Pages home) |
| `css/style.css` | Stylesheet shared by the report and the HTML edition |
| `img/` | Theoretical model and conceptual model (Graffoo) |
| `tei/history_of_linux.xml` | TEI encoding: full text, 84 references, 25 entities in standOff and the taxonomy, 34 relations |
| `xslt/tei2html.xsl` | XSLT 1.0 stylesheet from TEI to HTML5 |
| `scripts/tei2html.py` | Applies the stylesheet and writes `html/history_of_linux.html` |
| `scripts/tei2rdf.py` | Reads the TEI and writes `rdf/dataset.ttl` and `rdf/dataset.rdf` |
| `scripts/check.py` | Checks the outputs (text, relations, placeholders, links, report counts) |
| `html/history_of_linux.html` | Generated HTML edition |
| `rdf/ontology.ttl` | Properties defined for the project (`hol:`) |
| `rdf/dataset.ttl`, `rdf/dataset.rdf` | Generated RDF dataset (Turtle and RDF/XML) |

`.nojekyll` makes GitHub Pages serve every file as it is.

## Usage

From the repository root, with Python 3.9 or later (on Windows, `py` may replace `python`):

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r scripts/requirements.txt
python scripts/tei2html.py       # writes html/history_of_linux.html
python scripts/tei2rdf.py        # writes rdf/dataset.ttl and rdf/dataset.rdf
python scripts/check.py          # runs both scripts and all checks
```

`python scripts/check.py --stats` prints the counts used in the Results section of the report.

## URIs

Entities are identified as `https://claudiabriccolani.github.io/history-of-linux-structured-data/` + category + `/` + name, for example `.../person/torvalds`. The project properties use the namespace `.../ontology#`.
