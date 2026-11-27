# Which everyday costs have risen fastest since a given year?

An interactive dashboard of Singapore's Consumer Price Index (CPI). Pick any start year from 1961 to 2025, and a heatmap shows how prices in ten spending categories have changed between that year and the latest 12 months of data, compared against overall inflation (All Items).

It is built for anyone curious about the cost of living in Singapore who wants a quick answer to "what has got more expensive, and when?" without downloading and working through SingStat's tables. It also serves as a portfolio piece showing data preparation, calculation design and verification, alongside visual design.

**[View the dashboard](LINK-TO-GITHUB-PAGES)**

![Screenshot of the CPI dashboard in dark mode, start year 2021](docs/screenshot.png)

## How to use

- **Choose a start year** with the slider at the top (arrow keys also work once the slider is selected). The comparison always ends at the latest 12 months of data.
- **Choose categories** with the chips. *Select all* and *Clear all* reset them in one click. All Items always stays at the top of the table as the benchmark.
- **Read the heatmap.** Each cell shows the average price change per year over that period; darker orange means faster rises, and blue means prices fell. The far-right column shows the total change since the start year. Categories are ranked by total change, highest first.
- **Hover over any cell** for details: the period, the yearly rate, and the two CPI values being compared. Hovering over a total-change cell also shows the equivalent average rate per year.
- **Switch between dark and light mode** with the button in the top-right corner. The choice is remembered on your next visit.

## How the numbers are calculated

**Averages, not single months.** Each year is represented by the average of its 12 monthly CPI values. The end point is the average of the latest 12 months available, so the comparison always uses the newest data while still comparing a full year with a full year.

**Total change** is the latest-12-month average divided by the start-year average, minus one.

**Yearly rates in the time columns.** The heatmap splits the period into columns, and each cell shows the *average change per year* within that column, not the total change across it. This keeps columns of different lengths comparable: a 5-year column showing +3.0% means prices rose about 3% a year over those five years, not 3% in total.

**Column length depends on the start year.** To keep the table to at most 12 time columns, it uses the shortest step that fits:

| Start year | Each column covers |
| :--- | :--- |
| 2014–2025 | 1 year |
| 1966–2013 | 5 years |
| 1961–1965 | 10 years |

**The last column is different.** Every other column runs from one calendar year to another, so its length is simply the number of years between them. The last column runs from a calendar year to the latest 12 months, which do not line up with a calendar year. Its length is measured from the middle of the start year (1 July) to the middle of the latest 12-month period. When this comes to less than a year, as it does for the last column in the 1-year view, the column header is marked with an asterisk, and a note explains that the figure is shown as a yearly rate.

## Key design decisions

- **One question as the title.** The dashboard is framed around a single question, and every control serves it: a start year and a set of categories.
- **A heatmap rather than line charts.** A grid lets readers compare categories (down the rows) and periods (across the columns) at the same time, and spot which category drove inflation in which period.
- **All Items pinned as a benchmark.** Overall inflation always sits above a divider at the top, so each category can be judged against it, whichever categories are selected.
- **Categories in SingStat's official order.** The category chips follow the order of SingStat's CPI classification, not alphabetical order, so they match how the data is published. The table rows, by contrast, are ranked by total change.
- **A fixed colour scale.** The colour bands (below 0%, 0%, then 2-point steps up to above 8%) stay the same whatever the start year, so colours mean the same thing in every view. Colours are based on the rounded figure shown in the cell, so a cell always matches its legend band. Falls are shown in blue, a different hue from rises, so they stand out rather than looking like small increases.
- **The total-change column is not shaded.** It measures something different from the yearly rates, so it stays plain to avoid being read on the same colour scale.
- **Notes that appear only when needed.** Context appears beneath the table only when it applies: the asterisk note for a column shorter than a year, an overlap note when the start year is 2025, and a caution about early data when the start year is before 1983.
- **A single self-contained file.** The data and the fonts (Gelasio and Inter, trimmed to the characters the page uses) are embedded in `index.html`. The page makes no network requests and works offline.
- **Designed for desktop first.** The dashboard is expected to be viewed mostly on a computer. On a phone, the table scrolls sideways with the category names fixed in place.

## Verification

- **Reference values.** Before the build, total changes from 2021 to the latest 12 months (data to September 2026 at the time) were worked out for All Items, Food, and Housing & Utilities. The dashboard's figures matched all three to one decimal place.
- **Columns and totals agree.** For start years at every step-size boundary (1961, 1965, 1966, 2013, 2014, 2021 and 2025), compounding each column's yearly rate over that column's length and chaining the columns together gives the same result as the total-change column, for all 11 rows. The largest difference was about 0.00000000000002, a floating-point rounding error. This confirms the columns have no gaps or overlaps. (The displayed figures are rounded to one decimal place, so this cannot be reproduced exactly from the numbers on screen.)
- **Edge cases.** Checked by hand: start year 2025 (a single column shorter than a year), all categories cleared (only All Items shown, with a prompt to select a category), a single category selected, and start years before 1983 (early-data note shown).
- **Data checks.** The preparation script stops with an error if any of the 11 rows is missing or duplicated, if any monthly value is missing or blank, or if any year has fewer than 12 months.
- **Font check.** The script confirms that every character shown on the page exists in the embedded fonts, so no text falls back to a different font.

## Data

- **Source:** [Consumer Price Index (CPI), 2024 As Base Year, Monthly](https://data.gov.sg/datasets/d_bdaff844e3ef89d39fceb962ff8f0791/view), Singapore Department of Statistics, via data.gov.sg. Monthly data from January 1961 to the latest month available. The date the data was accessed is given in the dashboard's footer.
- **Index:** 2024 = 100.
- **Series used:** All Items plus SingStat's ten top-level categories: Food; Clothing & Footwear; Housing & Utilities; Household Durables & Services; Health; Transport; Information & Communication; Recreation, Sport & Culture; Education; Miscellaneous Goods & Services.
- **Licence:** [Singapore Open Data Licence version 1.0](https://data.gov.sg/open-data-licence). The fonts Gelasio and Inter are used under the SIL Open Font License; the licence files are in `fonts/`.

## Limitations

- **Long-run comparisons are approximate.** SingStat updates the basket of goods and services and the category weights every five years, so a comparison across several decades compares slightly different baskets.
- **Early figures are coarse.** Before 1983, some categories were updated infrequently (Information & Communication does not change until 1973), so early changes should be read as approximate.
- **The last column can cover less than a year.** In the 1-year view, the last column covers only some months and is shown as a yearly rate, which can make a short-term change look larger or smaller than it would over a full year. With a start year of 2025, the start year and the latest 12 months also overlap, so the comparison reflects less than a year of price change.
- **Yearly averages smooth out short-term movements.** Comparing annual averages hides price spikes and dips within a year.
- **Top-level categories only.** SingStat's data also breaks each category into subcategories, but the dashboard shows only the ten top-level categories.
- **Updates are manual.** The dashboard reflects the data at its last refresh, not the live dataset.

## Updating the data

The dashboard can be refreshed when SingStat releases new monthly figures:

1. Download the latest CSV from the data.gov.sg page above and save it as `CPI_data.csv`, replacing the old file.
2. Install the requirements (`pip install -r requirements.txt`; needs Python with pandas and fontTools).
3. Update the access date in the footer text in `prepare_data.py`.
4. Run `python prepare_data.py`. The script checks the data, detects the latest month, moves the 12-month window forward, recalculates everything and rebuilds `index.html`.
5. Open `index.html` in a browser to check the result. No web server or build step is needed.

## AI assistance

This dashboard was built with AI coding agents, with me directing the work:

- **Claude (chat)** helped me plan the dashboard, draft the prompts for the coding agent, and review each set of code changes before I accepted them.
- **Antigravity**, and later **Claude Code**, wrote the code: the data preparation script and the dashboard itself. The coding agent first produced a written plan and three visual directions as mock-ups, which I reviewed before any code was written.
- I set the requirements (the question, the calculations, the edge cases and the reference values to check against), chose the design direction, and tested the result.

## Author

**Ryan Tan**
[LinkedIn](LINK) · [HDB resale price dashboard](LINK) (my first dashboard)
