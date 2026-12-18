# Market source routes

Use the run's 12 required months. URLs in `market-routes.json` are discovery routes, not evidence. Open sources afresh. Work in this order; save each readable block immediately as one `market_sources` item with shared URL/provider/tier/retrieval date/file/locator and its observations. Capture table headers with rows; quotes must be verbatim. Set `reviewed:true` only after checking every observation in that item.

## 1. Copper and Aluminium

World Bank Pink Sheet monthly prices, USD/metric tonne: Copper is LME grade A cathodes/wire bar, physical settlement; Aluminum is LME primary unalloyed high-grade ingots, physical settlement. Map Aluminum to `Aluminium`.

For October 2025–September 2026, open the four `wb_pdf` links. Each PDF is one block holding six observations; read page 2 metals rows and the three named monthly columns.

| PDF issue | Monthly columns to capture |
|---|---|
| January 2026 | October–December 2025 |
| April 2026 | January–March 2026 |
| July 2026 | April–June 2026 |
| October 2026 | July–September 2026 |

Use monthly columns, not quarter/year averages. For other windows, start at `wb_index`: choose an already-published issue whose monthly headers include the latest required month, then earlier issues covering remaining gaps. A partial quarter may need an extra issue. Search `site:worldbank.org Pink Sheet <issue month year> PDF` if needed; open discovered links, never invent a future next-quarter URL. Keep source issue dates and resolve overlaps from the newest opened issue.

## 2. Silicon

Exact series: IMF silicon lumps CIF North West Europe, USD/metric tonne, monthly average. Try `imf_primary`; if the table is inaccessible or lacks required months, use `silicon_secondary`, the identical IMF-attributed IndexBox HTML table. Extract all required available rows in one block. Record its actual update date and `tier:secondary` with the fallback reason; do not label it a direct IMF retrieval. Preserve raw precision: the adapter rounds half-up. Do not substitute Chinese spot silicon or polysilicon.

## 3. China PPI

Open `nbs[month]` for each required month. Each release is one block. Save the signed national industrial producer OUTPUT (出厂) year-on-year percentage as `raw_value`; the adapter adds 100. Avoid input (购进), month-on-month and cumulative figures. For missing months search `site:stats.gov.cn YYYY年M月份 工业生产者出厂价格 同比`; verify the observation month in the article, not its later release date.
