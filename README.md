# xerox

Find Xerox printer drivers and manuals.

## Install

```
pip install -e .
```

## Usage

```python
from xerox import XeroxSupport

xerox = XeroxSupport()
results = xerox.search("Phaser 6510")
details = xerox.get_details(results[0])

for driver in details.drivers:
    print(driver.title, driver.download_url)
```

## CLI

```
python xerox.py "Phaser 6510"            # search for a product
python xerox.py "Phaser 6510" -d         # include driver & manual download links
python xerox.py "Phaser 6510" -d -s 2    # show details for the 2nd result
python xerox.py "Phaser 6510" --json     # output search results as JSON
python xerox.py "Phaser 6510" -d --json  # output full details as JSON
python xerox.py "Phaser 6510" --limit 10 # return up to 10 search results (default 5)
python xerox.py --refresh                # re-scrape the product list from xerox.com
```

### Options

| Flag | Description |
|---|---|
| `-d`, `--details` | Fetch drivers and manuals with download URLs |
| `-s N`, `--select N` | Pick which search result to show details for (default: 1) |
| `--json` | Output as JSON instead of plain text |
| `--limit N` | Max number of search results (default: 5) |
| `--refresh` | Refresh the local product list from the Xerox support site |
