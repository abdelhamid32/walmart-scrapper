# Walmart carousel scraper

This small tool scrapes product tiles from Walmart product carousels (the `ul[data-testid="carousel-container"]` blocks) and extracts title, link, image, badge, and price information.

Requirements
- Python 3.8+
- Install dependencies from `requirements.txt`.

Quick start (PowerShell)

```powershell
python -m pip install -r .\requirements.txt
# Run headless (recommended):
python .\scraper.py "https://www.walmart.com/" --headless --wait 4 --json output.json

# Run non-headless to see the browser (useful for debugging):
python .\scraper.py "https://www.walmart.com/" --wait 6
```

Notes
- This uses Selenium to execute page JavaScript and then parses the carousel HTML. If Walmart changes the markup, update the selectors in `scraper.py`.
- Some pages lazily load content; increase `--wait` if items are missing.
