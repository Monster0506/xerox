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
python xerox.py "Phaser 6510"        # search
python xerox.py "Phaser 6510" -d     # with download links
python xerox.py --refresh            # refresh product list
```
