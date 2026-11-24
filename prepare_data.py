"""
Offline Data Preparation Script for Singapore Consumer Price Index (CPI) Dashboard.
Reads CPI_data.csv, validates rows and values, computes annual and trailing 12-month
window averages, derives dynamic metadata, subsets required fonts, and generates
the self-contained index.html dashboard.
"""

import os
import io
import json
import base64
import pandas as pd
from fontTools import subset
from fontTools.ttLib import TTFont

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(SCRIPT_DIR, 'CPI_data.csv')
FONTS_DIR = os.path.join(SCRIPT_DIR, 'fonts')
INDEX_HTML_PATH = os.path.join(SCRIPT_DIR, 'index.html')

TARGET_CATEGORIES = [
    'Food',
    'Clothing & Footwear',
    'Housing & Utilities',
    'Household Durables & Services',
    'Health',
    'Transport',
    'Information & Communication',
    'Recreation, Sport & Culture',
    'Education',
    'Miscellaneous Goods & Services'
]
BENCHMARK_ROW = 'All Items'
ALL_11_ROWS = [BENCHMARK_ROW] + TARGET_CATEGORIES

MONTH_NAMES = {
    'Jan': 'January', 'Feb': 'February', 'Mar': 'March', 'Apr': 'April',
    'May': 'May', 'Jun': 'June', 'Jul': 'July', 'Aug': 'August',
    'Sep': 'September', 'Oct': 'October', 'Nov': 'November', 'Dec': 'December'
}

def parse_month_col(col_name):
    """Parse a column header like '2026Sep' into (year=2026, month_num=9, month_abbr='Sep')."""
    year = int(col_name[:4])
    m_abbr = col_name[4:]
    m_order = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    m_num = m_order.index(m_abbr) + 1
    return year, m_num, m_abbr

def prepare_cpi_data_and_fonts():
    if not os.path.exists(CSV_PATH):
        raise FileNotFoundError(f"Source file not found: {CSV_PATH}")

    df = pd.read_csv(CSV_PATH)
    if 'DataSeries' not in df.columns:
        raise ValueError("Expected column 'DataSeries' not found in CSV.")

    df['trimmed_label'] = df['DataSeries'].astype(str).str.strip()

    # 1. Validate exactly 11 target rows exist once
    for req_label in ALL_11_ROWS:
        matches = df[df['trimmed_label'] == req_label]
        if len(matches) == 0:
            raise ValueError(f"Required row '{req_label}' not found in CSV.")
        elif len(matches) > 1:
            raise ValueError(f"Duplicate row for '{req_label}' found in CSV ({len(matches)} occurrences).")

    sub_df = df[df['trimmed_label'].isin(ALL_11_ROWS)].copy()
    month_cols = [c for c in df.columns if c not in ('DataSeries', 'trimmed_label')]
    if len(month_cols) < 12:
        raise ValueError(f"Expected at least 12 month columns, found {len(month_cols)}.")

    # 2. Check for missing or blank values in the 11 rows
    for label in ALL_11_ROWS:
        row = sub_df[sub_df['trimmed_label'] == label][month_cols].iloc[0]
        na_mask = row.isna() | (row.astype(str).str.strip().str.lower() == 'na') | (row.astype(str).str.strip() == '')
        if na_mask.any():
            missing_cols = row[na_mask].index.tolist()
            raise ValueError(f"Missing/blank values detected in row '{label}' for columns: {missing_cols[:5]}")

    # 3. Dynamic metadata derivation from latest month
    latest_col = month_cols[0]  # First column is newest (e.g. 2026Oct or 2026Sep)
    latest_year, latest_m_num, latest_m_abbr = parse_month_col(latest_col)
    latest_month_display = f"{MONTH_NAMES[latest_m_abbr]} {latest_year}"

    # Handle December case
    if latest_m_num == 12:
        raise ValueError(
            f"Latest data month is December ({latest_col}). The trailing 12-month window equals a complete calendar year. "
            f"In this scenario, calendar year {latest_year} is fully complete and equals the trailing 12 months, "
            f"so elapsed time to the trailing window is 0. Please update configuration to set maxYear = {latest_year}."
        )

    trailing_12_cols = month_cols[:12]
    oldest_t12_col = trailing_12_cols[-1]
    oldest_t12_year, oldest_t12_m_num, oldest_t12_m_abbr = parse_month_col(oldest_t12_col)
    trailing_period_display = f"{oldest_t12_m_abbr} {oldest_t12_year} to {latest_m_abbr} {latest_year}"

    # Midpoint of trailing 12-month window:
    # A 12-month window ending on the last day of month M has its midpoint 6 months earlier:
    # midpoint = latest_year + (latest_m_num - 6.0) / 12.0
    trailing_midpoint = latest_year + (latest_m_num - 6.0) / 12.0

    start_year = 1961
    last_full_year = latest_year - 1

    # Overlap with last_full_year:
    # Overlapping months are from oldest_t12_m_abbr through Dec of last_full_year
    if oldest_t12_m_abbr == 'Dec':
        overlap_range = f"Dec {last_full_year}"
    else:
        overlap_range = f"{oldest_t12_m_abbr}–Dec {last_full_year}"

    elapsed_months = latest_m_num  # Exactly number of months elapsed in latest_year (e.g. 9 for Sep, 10 for Oct)
    number_words = {
        1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five',
        6: 'six', 7: 'seven', 8: 'eight', 9: 'nine', 10: 'ten', 11: 'eleven'
    }
    overlap_word = number_words.get(elapsed_months, str(elapsed_months))
    overlap_note = f"The comparison period overlaps {overlap_range}, so this reflects only about {overlap_word} months of price change."

    # 4. Compute all annual averages from 1961 to last_full_year and Trailing 12-month average
    month_names_list = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    series_data = {}

    for label in ALL_11_ROWS:
        row = sub_df[sub_df['trimmed_label'] == label].iloc[0]
        windows = {}
        for y in range(start_year, last_full_year + 1):
            y_cols = [f"{y}{m}" for m in month_names_list if f"{y}{m}" in sub_df.columns]
            if len(y_cols) == 12:
                windows[str(y)] = float(row[y_cols].astype(float).mean())
            else:
                raise ValueError(f"Year {y} has {len(y_cols)} months, expected 12.")

        windows['T12'] = float(row[trailing_12_cols].astype(float).mean())
        series_data[label] = {
            'windows': windows
        }

    metadata = {
        'source': 'Singapore Department of Statistics, Consumer Price Index (CPI), 2024 as base year, monthly, via data.gov.sg (Singapore Open Data Licence)',
        'latestMonthCol': latest_col,
        'latestMonthAbbr': latest_m_abbr,
        'latestMonthDisplay': latest_month_display,
        'trailingPeriodDisplay': trailing_period_display,
        'trailingEndYear': latest_year,
        'trailingMidpoint': trailing_midpoint,
        'minYear': start_year,
        'maxYear': last_full_year,
        'defaultYear': 2021,
        'overlapMonths': elapsed_months,
        'overlapWording': f"about {overlap_word} months",
        'overlapRange': overlap_range,
        'endpointTag': f"End: trailing 12 months ({latest_m_abbr} {latest_year})",
        'subtitle': f"Choose a start year and the categories to compare. Figures show how prices have changed from that year to the latest 12 months ({trailing_period_display}).",
        'footnoteSubyear': "† Covers less than a year; shown as a yearly rate.",
        'overlapNote': overlap_note,
        'earlyDataNote': "Early figures for some categories are updated infrequently (for example, Information & Communication does not change until 1973), so early changes should be read as approximate.",
        'footerText': f"Source: Singapore Department of Statistics, Consumer Price Index (CPI), 2024 as base year, monthly, via data.gov.sg (Singapore Open Data Licence). Data to {latest_month_display}. An index of 100 is the average price level in 2024. Long-run comparisons are approximate: the CPI tracks a fixed basket that is updated periodically, most recently rebased to 2024 = 100. The CPI measures average price changes and is not a cost-of-living index; individual experience will differ."
    }

    payload = {
        'metadata': metadata,
        'benchmark': BENCHMARK_ROW,
        'categories': TARGET_CATEGORIES,
        'series': series_data
    }

    # 5. Build full character set automatically from all text on page
    collected_texts = [
        "Which everyday costs have risen fastest since a given year?",
        metadata['subtitle'],
        "START YEAR",
        metadata['endpointTag'],
        "CATEGORIES", "Select all", "Clear all", "·",
        "Average price change per year",
        "≤0%", "0–2%", "2–4%", "4–6%", "6–8%", ">8%",
        "Category", "Total change since 2021",
        "Total change", "since",
        metadata['footnoteSubyear'],
        metadata['overlapNote'],
        metadata['earlyDataNote'],
        "Select at least one category to compare it with All Items.",
        metadata['footerText'],
        "CPI (2024 = 100):", "to", "About", "a year over", "years", "period", "average to the 12 months ending", "Trailing 12-month window", "months elapsed",
        "+0.0%", "-0.0%", "0.0%",
        "&", "=", "≤", ">", ";", "~", "?", "!", "@", "#", "$", "%", "^", "*", "(", ")", "_", "+", "-", "/", ",", ".", ":", "'", '"', "“", "”", "’", "–", "—", "−", "†", "·"
    ]
    # Add all category and benchmark names
    collected_texts.extend(ALL_11_ROWS)
    # Add years
    for y in range(start_year, latest_year + 1):
        collected_texts.append(str(y))

    full_text_sample = " ".join(collected_texts)
    charset_set = set(full_text_sample)
    # Add standard ASCII alphanumerics to guarantee full coverage
    for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz":
        charset_set.add(c)

    charset_string = "".join(sorted(list(charset_set)))

    # Verify coverage against font files
    gelasio_bold_path = os.path.join(FONTS_DIR, 'Gelasio', 'static', 'Gelasio-Bold.ttf')
    inter_reg_path = os.path.join(FONTS_DIR, 'Inter', 'static', 'Inter_18pt-Regular.ttf')
    inter_bold_path = os.path.join(FONTS_DIR, 'Inter', 'static', 'Inter_18pt-Bold.ttf')

    for p in [gelasio_bold_path, inter_reg_path, inter_bold_path]:
        if not os.path.exists(p):
            raise FileNotFoundError(f"Required font file not found: {p}")

    tt_g = TTFont(gelasio_bold_path)
    tt_ir = TTFont(inter_reg_path)
    tt_ib = TTFont(inter_bold_path)

    cmap_g = set(tt_g.getBestCmap().keys())
    cmap_ir = set(tt_ir.getBestCmap().keys())
    cmap_ib = set(tt_ib.getBestCmap().keys())

    missing_in_g = [c for c in charset_string if ord(c) not in cmap_g]
    missing_in_ir = [c for c in charset_string if ord(c) not in cmap_ir]
    missing_in_ib = [c for c in charset_string if ord(c) not in cmap_ib]

    if missing_in_ir:
        raise ValueError(f"Inter Regular is missing characters: {missing_in_ir}")
    if missing_in_ib:
        raise ValueError(f"Inter Bold is missing characters: {missing_in_ib}")

    print(f"Font coverage check passed:")
    print(f"  Total unique characters collected: {len(charset_string)}")
    print(f"  Missing in Inter (Regular & Bold): None")
    if missing_in_g:
        print(f"  Note: Gelasio Bold lacks {len(missing_in_g)} non-heading chars (only used for headings): {missing_in_g[:5]}")

    def subset_font(path, keep_layout=False):
        options = subset.Options()
        options.flavor = 'woff'
        if keep_layout:
            options.layout_features = ['*']  # Preserve tnum and other layout features
        font = subset.load_font(path, options)
        s = subset.Subsetter(options=options)
        s.populate(text=charset_string)
        s.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        data = buf.getvalue()
        b64 = base64.b64encode(data).decode('ascii')
        return len(data), b64

    sz_g_b, b64_g_b = subset_font(gelasio_bold_path, keep_layout=False)
    sz_i_r, b64_i_r = subset_font(inter_reg_path, keep_layout=True)
    sz_i_b, b64_i_b = subset_font(inter_bold_path, keep_layout=True)

    print(f"  Gelasio Bold subset size: {sz_g_b} bytes ({sz_g_b/1024:.1f} KB)")
    print(f"  Inter Regular (with tnum) size: {sz_i_r} bytes ({sz_i_r/1024:.1f} KB)")
    print(f"  Inter Bold (with tnum) size: {sz_i_b} bytes ({sz_i_b/1024:.1f} KB)")

    fonts = {
        'gelasio_bold': b64_g_b,
        'inter_regular': b64_i_r,
        'inter_bold': b64_i_b
    }

    return payload, fonts

def generate_index_html(payload, fonts):
    json_str = json.dumps(payload)
    meta = payload['metadata']

    html_template = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Which everyday costs have risen fastest since a given year?</title>
<style>
/* -------------------------------------------------------------
   EMBEDDED OFL FONTS (WOFF, SUBSETTED)
   Gelasio (Headings) & Inter (UI, Body & Data Cells with tnum)
   ------------------------------------------------------------- */
@font-face {{
    font-family: 'GelasioCustom';
    src: url('data:font/woff;charset=utf-8;base64,{fonts["gelasio_bold"]}') format('woff');
    font-weight: 700;
    font-style: normal;
    font-display: swap;
}}
@font-face {{
    font-family: 'InterCustom';
    src: url('data:font/woff;charset=utf-8;base64,{fonts["inter_regular"]}') format('woff');
    font-weight: 400;
    font-style: normal;
    font-display: swap;
}}
@font-face {{
    font-family: 'InterCustom';
    src: url('data:font/woff;charset=utf-8;base64,{fonts["inter_bold"]}') format('woff');
    font-weight: 600 700;
    font-style: normal;
    font-display: swap;
}}

/* -------------------------------------------------------------
   RESET & EDITORIAL STRAITS BASE STYLING
   ------------------------------------------------------------- */
*, *::before, *::after {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}}

body {{
    background-color: #F4EFEB;
    font-family: 'InterCustom', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #1F2421;
    line-height: 1.45;
    padding: 24px 24px 48px 24px;
    font-feature-settings: "tnum" 1;
    font-variant-numeric: tabular-nums;
    -webkit-font-smoothing: antialiased;
}}

.dashboard-card {{
    max-width: 1392px;
    width: 100%;
    margin: 0 auto;
    background: #FAF8F5;
    border: 1px solid #E6E0D6;
    border-radius: 3px;
    padding: 32px 36px;
    position: relative;
    box-shadow: 0 4px 20px rgba(45, 30, 20, 0.04);
}}

.dashboard-card::before {{
    content: '';
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 3px;
    background: #BA2616;
}}

/* Header */
.dashboard-header {{
    border-bottom: 1px solid #E8E2D8;
    padding-bottom: 20px;
    margin-bottom: 24px;
}}
.main-title {{
    font-family: 'GelasioCustom', Georgia, serif;
    font-size: 30px;
    font-weight: 700;
    line-height: 1.25;
    color: #1F2421;
    letter-spacing: -0.015em;
    margin-bottom: 8px;
}}
.subtitle {{
    font-size: 16px;
    color: #554F47;
    line-height: 1.45;
}}

/* Controls Section */
.controls-section {{
    background: #F4EFEB;
    border: 1px solid #E6DED4;
    padding: 20px 24px;
    border-radius: 4px;
    margin-bottom: 24px;
}}

.control-label {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #8C2216;
    text-transform: uppercase;
}}

.slider-group {{
    margin-bottom: 20px;
}}
.slider-header {{
    display: flex;
    align-items: baseline;
    gap: 12px;
    margin-bottom: 10px;
}}
.selected-year-display {{
    font-family: 'GelasioCustom', Georgia, serif;
    font-size: 24px;
    font-weight: 700;
    color: #BA2616;
}}
.endpoint-tag {{
    font-size: 13px;
    color: #7A7065;
    margin-left: auto;
}}

.slider-track-container {{
    position: relative;
    width: 100%;
}}

.cpi-slider {{
    width: 100%;
    accent-color: #BA2616;
    height: 6px;
    background: #DDD5C9;
    border-radius: 3px;
    cursor: pointer;
    outline: none;
    -webkit-appearance: none;
    appearance: none;
    margin: 0;
}}
.cpi-slider::-webkit-slider-thumb {{
    -webkit-appearance: none;
    appearance: none;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: #BA2616;
    cursor: pointer;
    border: none;
}}
.cpi-slider::-moz-range-thumb {{
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: #BA2616;
    border: none;
    cursor: pointer;
}}
.cpi-slider:focus-visible {{
    outline: 2px solid #BA2616;
    outline-offset: 3px;
}}

.slider-ticks {{
    position: relative;
    width: 100%;
    height: 20px;
    margin-top: 6px;
}}
.slider-tick-label {{
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    font-size: 12.5px;
    color: #8C8276;
    user-select: none;
    white-space: nowrap;
}}

.chips-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
}}
.chip-actions {{
    font-size: 12.5px;
}}
.btn-text {{
    background: none;
    border: none;
    color: #8C2216;
    font-weight: 600;
    cursor: pointer;
    font-size: 12.5px;
    padding: 2px 4px;
    font-family: inherit;
}}
.btn-text:hover {{
    text-decoration: underline;
}}
.btn-text:focus-visible {{
    outline: 2px solid #BA2616;
    border-radius: 2px;
}}
.action-sep {{
    color: #B5AB9E;
    margin: 0 4px;
}}

.chips-container {{
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
}}
.chip {{
    font-size: 13.5px;
    padding: 6px 12px;
    min-height: 34px;
    border-radius: 3px;
    border: 1px solid #D9CBBF;
    background: #FAF8F5;
    color: #4A4239;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    user-select: none;
    transition: background 0.1s, border-color 0.1s;
}}
.chip:hover {{
    border-color: #B89C8A;
}}
.chip-active {{
    background: #F5EAE0;
    border-color: #CFA48D;
    color: #8C2216;
    font-weight: 600;
}}
.chip-check {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 12px;
    height: 12px;
    color: #BA2616;
}}
.chip:not(.chip-active) .chip-check {{
    opacity: 0;
}}

/* Legend Bar (Always Shown) */
.legend-section {{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 12px;
    margin-bottom: 12px;
    min-height: 32px;
}}
.legend-title {{
    font-size: 12.5px;
    font-weight: 600;
    color: #554F47;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}}
.legend-bar {{
    display: flex;
    border: 1px solid #DDD5C8;
    border-radius: 2px;
    overflow: hidden;
}}
.legend-step {{
    padding: 4px 9px;
    font-size: 12.5px;
    font-weight: 600;
    text-align: center;
    min-width: 62px;
    user-select: none;
}}

/* Heatmap Table Section */
.table-scroll-wrapper {{
    overflow-x: auto;
    border: 1px solid #E4DCD2;
    background: #FAF8F5;
    border-radius: 2px;
    -webkit-overflow-scrolling: touch;
}}
.cpi-table {{
    width: max-content;
    min-width: 0;
    margin-right: auto;
    border-collapse: collapse;
    font-size: 14.5px;
    text-align: right;
}}
.cpi-table th {{
    background: #F3ECE4;
    color: #554E45;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.02em;
    padding: 8px 8px;
    border-bottom: 2px solid #D8CEC1;
}}
.cpi-table th.th-cat {{
    text-align: left;
    position: sticky;
    left: 0;
    background: #F3ECE4;
    z-index: 3;
    width: 195px;
    min-width: 195px;
    max-width: 195px;
    border-right: 1px solid #E4DCD2;
}}
.cpi-table th.th-time {{
    width: 82px;
    min-width: 82px;
    max-width: 88px;
    white-space: normal;
    line-height: 1.2;
    text-align: center;
}}
.cpi-table th.th-summary {{
    border-left: 2px solid #C4BAAC;
    background: #ECE5DC;
    color: #2D251E;
    width: 105px;
    min-width: 105px;
    max-width: 110px;
    white-space: normal;
    line-height: 1.25;
    text-align: center;
}}
.cpi-table th.th-interactive {{
    cursor: default;
}}

.cpi-table td {{
    padding: 0;
    height: 40px;
    border-bottom: 1px solid #ECE5DC;
}}
.cell-inner {{
    padding: 8px 8px;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    cursor: default;
}}
.cell-cat {{
    text-align: left;
    position: sticky;
    left: 0;
    background: #FAF8F5;
    z-index: 2;
    width: 195px;
    min-width: 195px;
    max-width: 195px;
    border-right: 1px solid #E8E0D5;
}}
.cell-cat .cat-wrapper {{
    padding: 8px 12px;
    color: #2D251E;
    white-space: normal;
    line-height: 1.25;
}}
.row-all-items .cell-cat {{
    background: #F5EEE6;
    font-weight: 700;
}}
.row-all-items td {{
    border-bottom: 2px solid #9C9081;
}}
.row-category .cell-cat .cat-wrapper {{
    font-weight: 500;
    color: #383129;
}}

.cell-data {{
    width: 82px;
    min-width: 82px;
    max-width: 88px;
}}

/* Fixed Colour Ramp Classes (WCAG AA Compliant >= 4.5:1) */
.c-grey  {{ background-color: #ECEEF0; color: #1F2421; }}
.c-step1 {{ background-color: #FEE9D7; color: #1F2421; }}
.c-step2 {{ background-color: #FDC59B; color: #1F2421; }}
.c-step3 {{ background-color: #F8965E; color: #1F2421; }}
.c-step4 {{ background-color: #C8440A; color: #FFFFFF; }}
.c-step5 {{ background-color: #A62113; color: #FFFFFF; }}

.cell-val {{
    font-weight: 600;
}}
.cell-summary {{
    border-left: 2px solid #C4BAAC;
    background: #FAF8F5;
    width: 105px;
    min-width: 105px;
    max-width: 110px;
}}
.summary-val {{
    font-weight: 700;
    font-size: 14.5px;
    color: #1F2421;
}}

/* Empty / No-Category State */
.info-banner {{
    background: #F7EFE6;
    border: 1px solid #E4D5C5;
    padding: 14px 18px;
    border-radius: 4px;
    margin-top: 14px;
    font-size: 14px;
    color: #7A3D18;
    font-weight: 500;
}}

/* Footnotes & Notes */
.table-notes-container {{
    margin-top: 14px;
}}
.note-item {{
    font-size: 13.5px;
    color: #6C6258;
    line-height: 1.5;
    margin-bottom: 4px;
}}
.note-item.footnote {{
    font-style: italic;
}}

/* Footer */
.dashboard-footer {{
    margin-top: 32px;
    padding-top: 20px;
    border-top: 1px solid #E6DFD4;
    font-size: 13px;
    line-height: 1.55;
    color: #7A7065;
}}

/* -------------------------------------------------------------
   GLOBAL FLOATING TOOLTIP LAYER (NEVER CLIPPED)
   ------------------------------------------------------------- */
#global-tooltip {{
    position: fixed;
    z-index: 999999;
    pointer-events: none;
    max-width: 460px;
    font-size: 14px;
    line-height: 1.35;
    padding: 9px 14px;
    border-radius: 5px;
    background: #1A1F26;
    color: #F8FAFC;
    box-shadow: 0 4px 18px rgba(0, 0, 0, 0.32);
    display: none;
    text-align: left;
    white-space: normal;
    word-break: break-word;
}}
#global-tooltip.visible {{
    display: block;
}}
.tt-line1 {{
    font-size: 15px;
    font-weight: 600;
    color: #F8FAFC;
    margin-bottom: 3px;
    white-space: nowrap; /* Stays on one line on desktop */
}}
.tt-line2 {{
    font-size: 14.5px;
    color: #FDBA74;
    margin-bottom: 3px;
}}
.tt-line3 {{
    font-size: 14px;
    color: #CBD5E1;
}}

/* -------------------------------------------------------------
   RESPONSIVE LAYOUT (PHONE TESTED AT 390px & 360px)
   ------------------------------------------------------------- */
@media (max-width: 640px) {{
    body {{
        padding: 12px 0 36px 0;
    }}
    .dashboard-card {{
        width: 100%;
        margin: 0;
        border-radius: 0;
        border-left: none;
        border-right: none;
        padding: 20px 14px;
    }}
    .main-title {{
        font-size: 24px;
    }}
    .subtitle {{
        font-size: 15px;
    }}
    .controls-section {{
        padding: 16px 14px;
    }}
    .selected-year-display {{
        font-size: 20px;
    }}
    .endpoint-tag {{
        font-size: 11.5px;
    }}
    .slider-tick-label {{
        font-size: 11px;
    }}
    .legend-section {{
        flex-wrap: wrap;
        justify-content: flex-start;
        gap: 8px;
    }}
    .legend-bar {{
        flex-wrap: wrap;
    }}
    .legend-step {{
        font-size: 11.5px;
        min-width: 54px;
        padding: 3px 6px;
    }}
    .cpi-table th.th-cat,
    .cpi-table td.cell-cat {{
        width: 130px;
        min-width: 130px;
        max-width: 130px;
    }}
    .cell-cat .cat-wrapper {{
        padding: 6px 6px;
        font-size: 12.5px;
        line-height: 1.2;
    }}
    .cpi-table th.th-time,
    .cpi-table td.cell-data {{
        width: 76px;
        min-width: 76px;
        max-width: 76px;
    }}
    .cpi-table th.th-summary,
    .cpi-table td.cell-summary {{
        width: 90px;
        min-width: 90px;
        max-width: 90px;
    }}
    .cell-inner {{
        padding: 6px 6px;
        font-size: 13.5px;
    }}
    .summary-val {{
        font-size: 13.5px;
    }}
    #global-tooltip {{
        max-width: calc(100vw - 20px);
    }}
    .tt-line1 {{
        white-space: normal; /* Allow wrapping on very small phone screens if title exceeds screen width */
        font-size: 14.5px;
    }}
    .tt-line2 {{
        font-size: 14px;
    }}
    .tt-line3 {{
        font-size: 13.5px;
    }}
}}
</style>
</head>
<body>

<main class="dashboard-card">
    <header class="dashboard-header">
        <h1 class="main-title">Which everyday costs have risen fastest since a given year?</h1>
        <p class="subtitle" id="dashboard-subtitle">{meta['subtitle']}</p>
    </header>

    <section class="controls-section">
        <div class="slider-group">
            <div class="slider-header">
                <span class="control-label">START YEAR</span>
                <span class="selected-year-display" id="year-display">{meta['defaultYear']}</span>
                <span class="endpoint-tag" id="endpoint-tag">{meta['endpointTag']}</span>
            </div>
            <div class="slider-track-container">
                <input type="range" class="cpi-slider" id="year-slider"
                       min="{meta['minYear']}"
                       max="{meta['maxYear']}"
                       step="1"
                       value="{meta['defaultYear']}"
                       aria-label="Start year for price comparison">
                <div class="slider-ticks" id="slider-ticks" aria-hidden="true">
                    <!-- Injected dynamically at true thumb positions -->
                </div>
            </div>
        </div>

        <div class="chips-group">
            <div class="chips-header">
                <span class="control-label">CATEGORIES</span>
                <div class="chip-actions">
                    <button type="button" class="btn-text" id="btn-select-all">Select all</button>
                    <span class="action-sep">·</span>
                    <button type="button" class="btn-text" id="btn-clear-all">Clear all</button>
                </div>
            </div>
            <div class="chips-container" id="chips-container">
                <!-- Injected via JavaScript -->
            </div>
        </div>
    </section>

    <section class="heatmap-section">
        <div class="legend-section" id="legend-section">
            <div class="legend-title" id="legend-title">Average price change per year</div>
            <div class="legend-bar" id="legend-bar">
                <div class="legend-step c-grey"><span class="legend-label">≤0%</span></div>
                <div class="legend-step c-step1"><span class="legend-label">0–2%</span></div>
                <div class="legend-step c-step2"><span class="legend-label">2–4%</span></div>
                <div class="legend-step c-step3"><span class="legend-label">4–6%</span></div>
                <div class="legend-step c-step4"><span class="legend-label">6–8%</span></div>
                <div class="legend-step c-step5"><span class="legend-label">&gt;8%</span></div>
            </div>
        </div>

        <div class="table-scroll-wrapper">
            <table class="cpi-table" id="heatmap-table">
                <thead>
                    <tr id="table-head-row">
                        <!-- Injected via JavaScript -->
                    </tr>
                </thead>
                <tbody id="table-body">
                    <!-- Injected via JavaScript -->
                </tbody>
            </table>
        </div>

        <div id="info-banner-container"></div>

        <div class="table-notes-container" id="table-notes-container">
            <!-- Dynamic notes: subyear footnote, overlap note, pre-1983 note -->
        </div>
    </section>

    <footer class="dashboard-footer">
        <p id="footer-text">{meta['footerText']}</p>
    </footer>
</main>

<!-- Floating Tooltip Container -->
<div id="global-tooltip" role="tooltip" aria-hidden="true"></div>

<!-- Embedded CPI Dataset -->
<script type="application/json" id="cpi-data">
{json_str}
</script>

<script>
(function() {{
    'use strict';

    // 1. Load embedded data
    const cpiPayload = JSON.parse(document.getElementById('cpi-data').textContent);
    const metadata = cpiPayload.metadata;
    const benchmarkKey = cpiPayload.benchmark; // "All Items"
    const allCategories = cpiPayload.categories;
    const series = cpiPayload.series;

    // State
    let currentStartYear = parseInt(metadata.defaultYear, 10);
    let selectedCategories = new Set(allCategories);

    // DOM Elements
    const yearSlider = document.getElementById('year-slider');
    const yearDisplay = document.getElementById('year-display');
    const sliderTicksContainer = document.getElementById('slider-ticks');
    const chipsContainer = document.getElementById('chips-container');
    const btnSelectAll = document.getElementById('btn-select-all');
    const btnClearAll = document.getElementById('btn-clear-all');
    const tableHeadRow = document.getElementById('table-head-row');
    const tableBody = document.getElementById('table-body');
    const infoBannerContainer = document.getElementById('info-banner-container');
    const tableNotesContainer = document.getElementById('table-notes-container');
    const globalTooltip = document.getElementById('global-tooltip');

    // -------------------------------------------------------------
    // SLIDER TICK PLACEMENT AT TRUE THUMB POSITIONS
    // -------------------------------------------------------------
    function renderSliderTicks() {{
        sliderTicksContainer.innerHTML = '';
        const min = parseInt(yearSlider.min, 10);
        const max = parseInt(yearSlider.max, 10);
        const thumbWidth = 18; // Exact thumb width in CSS
        const tickYears = [1961, 1970, 1980, 1990, 2000, 2010, 2020, max];

        tickYears.forEach(y => {{
            if (y < min || y > max) return;
            const f = (y - min) / (max - min);
            const span = document.createElement('span');
            span.className = 'slider-tick-label';
            span.textContent = y;
            // True center position: f * 100% + (0.5 - f) * thumbWidth
            span.style.left = `calc(${{f * 100}}% + ${{ (0.5 - f) * thumbWidth }}px)`;
            sliderTicksContainer.appendChild(span);
        }});
    }}

    // -------------------------------------------------------------
    // TOOLTIP FLOATING SYSTEM (NEVER CLIPPED)
    // -------------------------------------------------------------
    function showTooltip(targetEl) {{
        const l1 = targetEl.getAttribute('data-tt-l1');
        const l2 = targetEl.getAttribute('data-tt-l2');
        const l3 = targetEl.getAttribute('data-tt-l3');
        if (!l1) return;

        globalTooltip.innerHTML = `
            <div class="tt-line1">${{l1}}</div>
            <div class="tt-line2">${{l2}}</div>
            <div class="tt-line3">${{l3}}</div>
        `;
        globalTooltip.style.display = 'block';
        globalTooltip.style.visibility = 'hidden';

        const rect = targetEl.getBoundingClientRect();
        const ttW = globalTooltip.offsetWidth;
        const ttH = globalTooltip.offsetHeight;
        const padding = 10;

        // Horizontal: center on target, clamp within viewport
        let left = rect.left + (rect.width / 2) - (ttW / 2);
        if (left < padding) left = padding;
        if (left + ttW > window.innerWidth - padding) {{
            left = window.innerWidth - ttW - padding;
        }}

        // Vertical: default above, if too high or top row, place below
        let top = rect.top - ttH - 8;
        if (top < padding || rect.top < 85) {{
            top = rect.bottom + 8;
        }}
        if (top + ttH > window.innerHeight - padding) {{
            top = window.innerHeight - ttH - padding;
        }}

        globalTooltip.style.left = `${{Math.round(left)}}px`;
        globalTooltip.style.top = `${{Math.round(top)}}px`;
        globalTooltip.style.visibility = 'visible';
        globalTooltip.classList.add('visible');
    }}

    function hideTooltip() {{
        globalTooltip.classList.remove('visible');
        globalTooltip.style.display = 'none';
    }}

    // Global listeners for desktop and touch
    document.addEventListener('mouseover', (e) => {{
        const trigger = e.target.closest('[data-tt-l1]');
        if (trigger) {{
            showTooltip(trigger);
        }}
    }});
    document.addEventListener('mouseout', (e) => {{
        const trigger = e.target.closest('[data-tt-l1]');
        if (trigger) {{
            hideTooltip();
        }}
    }});
    document.addEventListener('click', (e) => {{
        const trigger = e.target.closest('[data-tt-l1]');
        if (trigger) {{
            e.stopPropagation();
            showTooltip(trigger);
        }} else {{
            hideTooltip();
        }}
    }});

    // -------------------------------------------------------------
    // CALCULATION & BUCKETING ENGINE
    // -------------------------------------------------------------
    function computeBuckets(startYear) {{
        const trailingEndYear = metadata.trailingEndYear;
        const candidateSizes = [1, 5, 10];
        let chosenS = 10;
        let chosenCols = [];

        for (const S of candidateSizes) {{
            const cols = [];
            let curr = startYear;
            while (curr + S < trailingEndYear) {{
                cols.push({{
                    startYear: curr,
                    endYear: curr + S,
                    isFinal: false
                }});
                curr += S;
            }}
            cols.push({{
                startYear: curr,
                endYear: trailingEndYear,
                isFinal: true
            }});
            if (cols.length <= 12) {{
                chosenS = S;
                chosenCols = cols;
                break;
            }}
        }}

        // Attach elapsed time dt and subyear marker
        for (const col of chosenCols) {{
            if (col.isFinal) {{
                col.dt = metadata.trailingMidpoint - (col.startYear + 0.5);
                col.isSubyear = (col.dt < 1.0);
            }} else {{
                col.dt = col.endYear - col.startYear;
                col.isSubyear = false;
            }}
            col.label = `${{col.startYear}}–${{col.endYear}}${{col.isSubyear ? '†' : ''}}`;
            col.headerHtml = `${{col.startYear}}–<br>${{col.endYear}}${{col.isSubyear ? '†' : ''}}`;
        }}

        return chosenCols;
    }}

    function getWindowValue(catName, yearKey) {{
        const catObj = series[catName];
        if (!catObj || !catObj.windows) return null;
        return catObj.windows[yearKey] || null;
    }}

    function roundToOneDecimal(num) {{
        return Math.round(num * 10) / 10;
    }}

    function formatPercent(pctVal) {{
        const rounded = roundToOneDecimal(pctVal);
        if (Math.abs(rounded) < 0.05) return '0.0%';
        const sign = rounded > 0 ? '+' : '';
        return `${{sign}}${{rounded.toFixed(1)}}%`;
    }}

    function getColorClass(rate) {{
        const pct = rate * 100;
        const rounded = roundToOneDecimal(pct);
        if (rounded <= 0.0) return 'c-grey';
        if (rounded <= 2.0) return 'c-step1';
        if (rounded <= 4.0) return 'c-step2';
        if (rounded <= 6.0) return 'c-step3';
        if (rounded <= 8.0) return 'c-step4';
        return 'c-step5';
    }}

    // -------------------------------------------------------------
    // RENDER FUNCTIONS
    // -------------------------------------------------------------
    function renderChips() {{
        chipsContainer.innerHTML = '';
        allCategories.forEach(cat => {{
            const chip = document.createElement('div');
            const isActive = selectedCategories.has(cat);
            chip.className = `chip ${{isActive ? 'chip-active' : ''}}`;
            chip.setAttribute('role', 'checkbox');
            chip.setAttribute('aria-checked', isActive ? 'true' : 'false');
            chip.tabIndex = 0;
            // Use inline SVG tick instead of unicode glyph
            chip.innerHTML = `
                <span class="chip-check">
                    <svg viewBox="0 0 12 12" width="12" height="12">
                        <path d="M2.5 6.5l2.5 2.5 4.5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                </span>
                <span class="chip-text">${{cat}}</span>
            `;

            const toggle = () => {{
                if (selectedCategories.has(cat)) {{
                    selectedCategories.delete(cat);
                }} else {{
                    selectedCategories.add(cat);
                }}
                renderChips();
                renderTable();
            }};

            chip.addEventListener('click', toggle);
            chip.addEventListener('keydown', (e) => {{
                if (e.key === ' ' || e.key === 'Enter') {{
                    e.preventDefault();
                    toggle();
                }}
            }});
            chipsContainer.appendChild(chip);
        }});
    }}

    function renderTable() {{
        const columns = computeBuckets(currentStartYear);
        let hasSubyearColumn = false;

        // 1. Table Headers
        let theadHtml = `<th class="th-cat" scope="col">Category</th>`;
        columns.forEach(col => {{
            if (col.isSubyear) hasSubyearColumn = true;
            if (col.isFinal) {{
                const ttL1 = `${{col.startYear}}–${{col.endYear}} period`;
                const ttL2 = `${{col.startYear}} average to the 12 months ending ${{metadata.latestMonthDisplay}}`;
                const ttL3 = `Trailing 12-month window (~${{Math.round(col.dt * 12)}} months elapsed)`;
                theadHtml += `<th class="th-time th-interactive" scope="col"
                                  data-tt-l1="${{ttL1}}"
                                  data-tt-l2="${{ttL2}}"
                                  data-tt-l3="${{ttL3}}">${{col.headerHtml}}</th>`;
            }} else {{
                theadHtml += `<th class="th-time" scope="col">${{col.headerHtml}}</th>`;
            }}
        }});
        theadHtml += `<th class="th-summary" scope="col">Total change<br>since ${{currentStartYear}}</th>`;
        tableHeadRow.innerHTML = theadHtml;

        // 2. Compute category cumulative changes & sort
        const activeRows = [];
        allCategories.forEach(cat => {{
            if (selectedCategories.has(cat)) {{
                const wStart = getWindowValue(cat, String(currentStartYear));
                const wEnd = getWindowValue(cat, 'T12');
                const cum = (wEnd / wStart) - 1;
                activeRows.push({{
                    category: cat,
                    cum: cum,
                    wStart: wStart,
                    wEnd: wEnd
                }});
            }}
        }});

        // Sort descending by cumulative change, ties broken alphabetically
        activeRows.sort((a, b) => {{
            if (Math.abs(b.cum - a.cum) > 1e-9) {{
                return b.cum - a.cum;
            }}
            return a.category.localeCompare(b.category);
        }});

        // Benchmark All Items row (always pinned at top)
        const wStartBenchmark = getWindowValue(benchmarkKey, String(currentStartYear));
        const wEndBenchmark = getWindowValue(benchmarkKey, 'T12');
        const cumBenchmark = (wEndBenchmark / wStartBenchmark) - 1;
        const benchmarkRowData = {{
            category: benchmarkKey,
            cum: cumBenchmark,
            wStart: wStartBenchmark,
            wEnd: wEndBenchmark,
            isBenchmark: true
        }};

        const rowsToRender = [benchmarkRowData, ...activeRows];

        // 3. Render Table Rows
        let tbodyHtml = '';
        rowsToRender.forEach(rowData => {{
            const cat = rowData.category;
            const isBenchmark = !!rowData.isBenchmark;
            const trClass = isBenchmark ? 'row-all-items' : 'row-category';

            let trHtml = `<tr class="${{trClass}}">`;
            trHtml += `<td class="cell-cat"><div class="cat-wrapper">${{cat}}</div></td>`;

            // Time column cells
            columns.forEach(col => {{
                const wS = getWindowValue(cat, String(col.startYear));
                const wE = col.isFinal ? getWindowValue(cat, 'T12') : getWindowValue(cat, String(col.endYear));
                const ratio = wE / wS;
                const annRate = Math.pow(ratio, 1.0 / col.dt) - 1;

                const cClass = getColorClass(annRate);
                const displayRate = formatPercent(annRate * 100);

                const ttL1 = `${{cat}}: ${{col.startYear}}–${{col.endYear}}`;
                let ttL2 = `${{displayRate}} a year`;
                if (col.isSubyear) {{
                    const nMonths = Math.round(col.dt * 12);
                    ttL2 = `${{displayRate}} a year (about ${{nMonths}} months)`;
                }}
                const ttL3 = `CPI (2024 = 100): ${{wS.toFixed(2)}} to ${{wE.toFixed(2)}}`;

                trHtml += `<td class="cell-data ${{cClass}}">
                    <div class="cell-inner"
                         data-tt-l1="${{ttL1}}"
                         data-tt-l2="${{ttL2}}"
                         data-tt-l3="${{ttL3}}">
                        <span class="cell-val">${{displayRate}}</span>
                    </div>
                </td>`;
            }});

            // Summary cell: plain bold, no shading
            const cumStr = formatPercent(rowData.cum * 100);
            const totalElapsedYears = metadata.trailingMidpoint - (currentStartYear + 0.5);
            const cumAnnRate = Math.pow(rowData.wEnd / rowData.wStart, 1.0 / totalElapsedYears) - 1;
            const cumAnnStr = formatPercent(cumAnnRate * 100);

            const sumL1 = `${{cat}}: ${{cumStr}} since ${{currentStartYear}}`;
            const sumL2 = `About ${{cumAnnStr}} a year over ${{totalElapsedYears.toFixed(2)}} years`;
            const sumL3 = `CPI (2024 = 100): ${{rowData.wStart.toFixed(2)}} to ${{rowData.wEnd.toFixed(2)}}`;

            trHtml += `<td class="cell-summary">
                <div class="cell-inner"
                     data-tt-l1="${{sumL1}}"
                     data-tt-l2="${{sumL2}}"
                     data-tt-l3="${{sumL3}}">
                    <span class="summary-val">${{cumStr}}</span>
                </div>
            </td>`;

            trHtml += `</tr>`;
            tbodyHtml += trHtml;
        }});

        tableBody.innerHTML = tbodyHtml;

        // 4. Handle Edge Case: All categories cleared
        if (selectedCategories.size === 0) {{
            infoBannerContainer.innerHTML = `
                <div class="info-banner" role="status">
                    Select at least one category to compare it with All Items.
                </div>
            `;
        }} else {{
            infoBannerContainer.innerHTML = '';
        }}

        // 5. Handle Notes beneath the Heatmap
        let notesHtml = '';
        if (hasSubyearColumn) {{
            notesHtml += `<p class="note-item footnote">${{metadata.footnoteSubyear}}</p>`;
        }}
        if (currentStartYear === metadata.maxYear) {{
            notesHtml += `<p class="note-item">${{metadata.overlapNote}}</p>`;
        }}
        if (currentStartYear < 1983) {{
            notesHtml += `<p class="note-item">${{metadata.earlyDataNote}}</p>`;
        }}
        tableNotesContainer.innerHTML = notesHtml;
    }}

    // -------------------------------------------------------------
    // EVENT LISTENERS
    // -------------------------------------------------------------
    yearSlider.addEventListener('input', (e) => {{
        currentStartYear = parseInt(e.target.value, 10);
        yearDisplay.textContent = currentStartYear;
        renderTable();
    }});

    btnSelectAll.addEventListener('click', () => {{
        selectedCategories = new Set(allCategories);
        renderChips();
        renderTable();
    }});

    btnClearAll.addEventListener('click', () => {{
        selectedCategories.clear();
        renderChips();
        renderTable();
    }});

    // Initialize
    renderSliderTicks();
    renderChips();
    renderTable();

}})();
</script>
</body>
</html>'''

    with open(INDEX_HTML_PATH, 'w', encoding='utf-8') as f:
        f.write(html_template)
    print(f"Generated standalone dashboard: {INDEX_HTML_PATH} ({os.path.getsize(INDEX_HTML_PATH)} bytes)")

if __name__ == '__main__':
    print("Executing offline CPI data preparation and dashboard generation...")
    payload, fonts = prepare_cpi_data_and_fonts()
    generate_index_html(payload, fonts)
    print("Done! Dashboard generated successfully.")
