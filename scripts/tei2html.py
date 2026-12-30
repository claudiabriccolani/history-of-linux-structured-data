"""Transform the TEI encoding of "History of Linux" into an HTML page.

Applies xslt/tei2html.xsl to tei/history_of_linux.xml with lxml and
writes html/history_of_linux.html.

Usage (from the repository root):
    python scripts/tei2html.py
"""

from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
TEI_FILE = ROOT / "tei" / "history_of_linux.xml"
XSLT_FILE = ROOT / "xslt" / "tei2html.xsl"
HTML_FILE = ROOT / "html" / "history_of_linux.html"


def main():
    transform = etree.XSLT(etree.parse(str(XSLT_FILE)))
    result = transform(etree.parse(str(TEI_FILE)))
    for entry in transform.error_log:
        print(entry)
    HTML_FILE.write_bytes(bytes(result))
    print(f"Wrote {HTML_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
