# AWS PUE/WUE transcription (2026-12-16)

Source page: https://sustainability.aboutamazon.com/products-services/aws-cloud
("See available regions PUE and WUE" panel). Official CSV:
https://sustainability.aboutamazon.com/content/dam/sustainability-marketing-site/12-the-cloud/aws-pue-wue.csv
(blocked by this sandbox's network proxy, so the table rows were transcribed cell by cell
from the page's accessibility tree; values were not retyped from memory).
Methodology: https://sustainability.aboutamazon.com/pue-methodology.pdf

Definitions quoted from the page (paraphrased where noted):
- Calendar-year averages, January 1 to December 31.
- "—": AWS operated data centers there for less than 12 months (no value).
- "N/A": AWS did not use any water to cool data centers it operates there.
- WUE = liters of water **withdrawn** per kWh of IT load (not consumption).

The panel on 2026-12-16 listed exactly the 20 regions above (ending with Europe (London)).
The CSV may contain more regions. Region codes (us-east-1 etc.) were added by ComputeCarbon
from AWS's public region list; AWS's table uses names only.
To refresh: allow sustainability.aboutamazon.com in the environment network policy, then
run `python scripts/import_efficiency.py --aws-csv <downloaded csv>`.
