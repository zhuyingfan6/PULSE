# Compact research input

Use `scripts/adapter.py`. Do not author six spreadsheet arrays, IDs, cell addresses, calculated PPI values or 48 repeated provenance objects. Supply source records once; the adapter expands them for the unchanged validator and six-sheet builder. It contains no prices or news answers.

```sh
python scripts/adapter.py init --as-of YYYY-MM-DD --out /writable/run/compact.json
python scripts/adapter.py compile /writable/run/compact.json --out /writable/run/run.json
python scripts/adapter.py build /writable/run/compact.json --out /writable/run/China_Electricity_Weekly.xlsx
```

Use actual paths. `init` prints the reporting week and required months and refuses to overwrite existing research. Edit the compact JSON as evidence arrives. `compile` reports missing months, article/organization/provider counts, mix and representative validation errors. It never blocks news research on incomplete prices. `build` also compiles and validates, then exports the workbook; unmet criteria produce `_DRAFT.xlsx` and exit code 2. Exit 1 indicates malformed compact input, such as an unknown series or duplicate observation; fix that precise record. Exit 0 means the existing checks and researcher attestations passed, not independent proof of truth. Full validation details remain in `run.validation.json`.

The default compiled run is `run.json` beside the compact input. `--run-out` can select another path for build. Source captures are UTF-8 text below the compact JSON directory. If compiling into a different directory, the adapter copies their exact bytes into that directory's `evidence/` folder; it does not generate source text. Keep originals, tool-returned URLs and retrieval evidence. `--template` can select the immutable reference asset; otherwise the packaged asset is used.

## One top-level object

```json
{
  "as_of": "2026-10-24",
  "market_sources": [],
  "articles": []
}
```

This empty shape is intentionally incomplete. Use the actual execution date. The default reporting period is the previous complete Monday–Sunday in Asia/Hong_Kong. The 12 market months end in the last completed calendar month before `as_of`, independently of the news week; missing observations remain explicit gaps rather than shifting the window. For an explicit historical request, optionally supply both `week_start` and `week_end` as ISO dates. `publisher_org_aliases` may map alternative publisher names to one canonical organization ID.

There is one `reviewed` boolean per source. Set it true only after reading that actual source and checking every included observation or article/provider claim derived from it. The adapter propagates this attestation to the detailed ledger. It never sets true because a URL looks plausible, a file exists, or a number has been supplied.

## Market sources

One object per captured source document/table, with common metadata once:

| Field | Value |
|---|---|
| `url` | Actual source URL opened |
| `provider` | `World Bank`, `IMF`, or `National Bureau of Statistics of China` for the corresponding primary series; actual publisher name for a secondary source |
| `tier` | `primary` or `secondary` |
| `retrieved_at` | Actual ISO timestamp with UTC offset, e.g. `2026-10-24T10:30:00+08:00` |
| `file` | Relative path to the captured/extracted UTF-8 source text |
| `locator` | Source table/page/row context shared by observations |
| `reviewed` | Boolean covering every observation from this source |
| `observations` | Array described below |

Optional `source_vintage` records release/edition. A secondary source also needs `limitation` describing its status and any unavailable primary comparison. Each observation contains only:

```json
{"series":"Copper","month":"YYYY-MM","raw_value":null,"quote":"Exact source value row"}
```

Replace null with an actual JSON number found in the source; null remains a missing draft value. Optional observation `locator` overrides the shared locator. `quote` must occur in the saved capture. When month labels appear in a separate table header, capture that header with the original value rows and use the locator to identify the correct column; do not synthesize a combined quotation. Include metric/unit headings too. Each series/month may occur only once; resolve conflicting sources explicitly before compilation. Optional `source_vintage` is also included in the generated locator so it remains visible in QualityCheck.

| `series` | Required meaning | Adapter transformation |
|---|---|---|
| `Copper` | World Bank monthly copper benchmark, USD/metric tonne | Preserves raw value |
| `Aluminium` | World Bank monthly aluminium benchmark, USD/metric tonne | Preserves raw value |
| `Silicon` | IMF silicon lumps CIF North West Europe, monthly USD/metric tonne | Rounds raw value half up to whole dollars |
| `China PPI` | NBS total industrial producer OUTPUT/ex-factory YoY percent | Computes index = 100 + signed raw percentage |

A single World Bank PDF can contain both Copper and Aluminium observations. A silicon table may contain all 12 months. NBS observations may share one source if that source actually supplies them. The source defines what can be grouped; do not combine unrelated captures into a fictitious source. All 48 observations remain mandatory. The adapter derives exact benchmark IDs, currency, units, target cells, transformed values and detailed provenance without substituting a different series.

## Articles with their providers

Each `articles` object has:

| Field | Value |
|---|---|
| `url` | Actual canonical article URL; optional `opened_url` records a different full document actually opened |
| `title`, `published_date` | Original title and ISO publication date |
| `event_id` | Canonical event/disclosure key; reposts of one event share the same key and must be deduplicated |
| `publisher` | Displayed publisher label |
| `publisher_org` | Canonical original publishing organization; aliases/shared owners count once |
| `publisher_ownership_note` | Evidence for publisher identity/ownership, not an assumption from its hostname |
| `retrieved_at`, `file`, `reviewed` | Same capture and review meanings as market sources |
| `geography` | Evidenced location or China-supplier overseas scope |
| `kind` | `bidding` or `nonbidding` based on the substantive disclosure |
| `categories` | Array of evidenced equipment categories, using codes below or exact workbook labels |
| `quote` | Exact substantive supporting text present in the capture |
| `facts`, `analysis` | Supported facts and clearly distinguished interpretation |
| `suppliers` | Array of supported provider records; use `[]` if none are disclosed |

If no supported provider is named, include `supplier_absence_reason`. Use optional `event_date`, `interpretation_limits` and `publisher_origin` when needed. An older event needs a genuinely new in-week disclosure, described with `new_disclosure: true`, `new_material_facts` and `date_rationale`; a later repost date alone does not qualify.

Each supplier is nested only under the article supporting it:

```json
{
  "name": "Exact disclosed provider name",
  "role": "manufacturer",
  "categories": ["transformer"],
  "quote": "Exact passage naming this provider, its equipment and role",
  "locator": "Page, paragraph, or procurement lot with its header"
}
```

Optional `name_cn` supplies a disclosed Chinese alias. Otherwise the adapter uses the original name in both name columns, without inventing a translation. Roles are `manufacturer`, `supplier`, `awarded_supplier`, `candidate`, `contractor`, `developer`. A buyer or procurement agent is not a supplier merely because it is named. Preserve candidate versus award versus product-development status. Provider categories must come from that provider's own evidence; they are never copied automatically from the article categories. The source's single `reviewed` flag attests that these specific relationships were checked too.

| Short code | Workbook category |
|---|---|
| `cable` | Transmission and Distribution Cable |
| `transformer` | Transmission and Distribution Transformer |
| `switchgear` | Transmission and Distribution Switchgear |
| `overhead` | Transmission and Distribution Overhead Lines |
| `metering` | Electricity Metering |
| `protection` | Electronics for Substation Protection and Control System |

The adapter sorts articles by date, organization and URL, assigns IDs, expands source/category pairs, assigns consistent supplier IDs, copies exact source references into dependent rows, and generates the detailed evidence mapping. It preserves the existing acceptance gates: at least 10 distinct publishing organizations and articles, 48 supported observations, at least 10 supported supplier/article pairs, a 30–70% bidding share, and reviewed real sources. The reference's six equipment categories remain valid choices; weekly category coverage is informational, not another acceptance quota. It does not impose 14–16 articles or 12 organizations as extra targets.

The full source text, quotes, dates, definitions and provider relationships remain the evidence. The generated output and booleans do not independently establish truth. Preserve partial records on a failed retrieval, continue other useful research, and report an honest draft if any final criterion remains unmet.
