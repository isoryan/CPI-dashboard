"""
Offline Data Preparation Script for Singapore Consumer Price Index (CPI) Dashboard.
Reads CPI_data.csv, validates rows and values, computes annual and trailing 12-month
window averages, derives dynamic metadata, subsets required fonts, and generates
the self-contained index.html dashboard.
"""

import os
import io
import re
import json
import base64
import html as html_lib
from html.parser import HTMLParser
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

# Short display labels for row names and chips. Data keys and tooltips keep the
# official SingStat names. Only names that would wrap in the category column of
# the 12-column view at 1440px are shortened.
DISPLAY_LABELS = {
    'Miscellaneous Goods & Services': 'Misc. Goods & Services',
    'Household Durables & Services': 'Household Durables & Svcs.',
}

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

def prepare_cpi_data():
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
        'footnoteSubyear': "* Covers less than a year; shown as a yearly rate.",
        'overlapNote': overlap_note,
        'earlyDataNote': "Early figures for some categories are updated infrequently (for example, Information & Communication does not change until 1973), so early changes should be read as approximate.",
    }

    payload = {
        'metadata': metadata,
        'benchmark': BENCHMARK_ROW,
        'categories': TARGET_CATEGORIES,
        'displayLabels': {k: DISPLAY_LABELS.get(k, k) for k in ALL_11_ROWS},
        'series': series_data
    }

    return payload


# -------------------------------------------------------------
# FONT COVERAGE: characters are collected by scanning the finished page
# (text nodes, visible attributes, every string literal in the inline script,
# and every key/value/number in the embedded JSON), never from a typed list.
# -------------------------------------------------------------
class _PageScanner(HTMLParser):
    VISIBLE_ATTRS = ('aria-label', 'title', 'alt', 'placeholder', 'value')
    GELASIO_CLASSES = ('main-title', 'selected-year-display')

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.gelasio_text, self.scripts = [], [], []
        self._raw = None          # 'style' / 'script' while inside one
        self._script_type = None
        self._gelasio_depth = 0   # >0 while inside a Gelasio-styled element

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('style', 'script'):
            self._raw, self._script_type = tag, a.get('type')
        classes = (a.get('class') or '').split()
        if self._gelasio_depth or any(c in self.GELASIO_CLASSES for c in classes):
            self._gelasio_depth += 1
        for k in self.VISIBLE_ATTRS:
            if a.get(k):
                self.text.append(a[k])

    def handle_endtag(self, tag):
        if tag in ('style', 'script'):
            self._raw = None
        if self._gelasio_depth:
            self._gelasio_depth -= 1

    def handle_data(self, data):
        if self._raw == 'style':
            return
        if self._raw == 'script':
            self.scripts.append((self._script_type, data))
            return
        self.text.append(data)
        if self._gelasio_depth:
            self.gelasio_text.append(data)


def _js_string_literals(src):
    """Return the text of every '...', "..." and `...` literal in JS source,
    including literals nested inside ${...} template expressions. Comments are skipped."""
    out, n = [], len(src)
    simple_escapes = {'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0'}

    def read_escape(j):
        """src[j] is a backslash. Return (decoded text, index after the escape).
        Handles \\uXXXX, \\u{X...}, \\xXX, the single-letter escapes and line continuations."""
        c = src[j + 1]
        if c == 'u' and src[j + 2] == '{':
            end = src.index('}', j + 3)
            return chr(int(src[j + 3:end], 16)), end + 1
        if c == 'u':
            return chr(int(src[j + 2:j + 6], 16)), j + 6
        if c == 'x':
            return chr(int(src[j + 2:j + 4], 16)), j + 4
        if c == '\r' and src[j + 2:j + 3] == '\n':
            return '', j + 3
        if c in '\n\r\u2028\u2029':
            return '', j + 2
        return simple_escapes.get(c, c), j + 2

    def scan_code(i, stop_at_brace=False):
        depth = 0
        while i < n:
            c = src[i]
            if c in '\'"':
                j, buf = i + 1, []
                while src[j] != c:
                    if src[j] == '\\':
                        ch, j = read_escape(j)
                        buf.append(ch); continue
                    buf.append(src[j]); j += 1
                out.append(''.join(buf)); i = j + 1; continue
            if c == '`':
                i = scan_template(i + 1); continue
            if src.startswith('//', i):
                j = src.find('\n', i); i = n if j < 0 else j; continue
            if src.startswith('/*', i):
                i = src.index('*/', i) + 2; continue
            if stop_at_brace:
                if c == '{':
                    depth += 1
                elif c == '}':
                    if depth == 0:
                        return i + 1
                    depth -= 1
            i += 1
        return i

    def scan_template(i):
        buf = []
        while True:
            c = src[i]
            if c == '\\':
                ch, i = read_escape(i)
                buf.append(ch); continue
            if c == '`':
                out.append(''.join(buf)); return i + 1
            if src.startswith('${', i):
                out.append(''.join(buf)); buf = []
                i = scan_code(i + 2, stop_at_brace=True); continue
            buf.append(c); i += 1

    scan_code(0)
    return out


def _json_strings(obj):
    """Every key, string value and number (as text) in a JSON structure."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _json_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _json_strings(v)
    elif obj is not None and not isinstance(obj, bool):
        yield str(obj)


def collect_page_characters(page_html):
    """Return (all visible characters, characters drawn in Gelasio) for a finished page."""
    sc = _PageScanner()
    sc.feed(page_html)
    texts = list(sc.text)
    gelasio = list(sc.gelasio_text)
    for script_type, src in sc.scripts:
        if script_type == 'application/json':
            data = json.loads(src)
            texts.extend(_json_strings(data))
            # The year display (Gelasio) shows every selectable start year.
            m = data['metadata']
            gelasio.extend(str(y) for y in range(m['minYear'], m['maxYear'] + 1))
        else:
            for lit in _js_string_literals(src):
                # Markup inside JS strings is not visible text; entities are.
                texts.append(html_lib.unescape(re.sub(r'<[^>]*>', ' ', lit)))
    # Collapsible whitespace (newlines, tabs) renders as an ordinary space, which
    # needs a glyph too; other characters (including non-breaking spaces) are kept.
    def chars(strings):
        return {(' ' if c in ' \t\r\n\f' else c) for t in strings for c in t}
    visible, gelasio_chars = chars(texts), chars(gelasio)
    # CSS text-transform (e.g. the uppercase legend title) can change letter case,
    # so both cases of every scanned letter are required.
    visible |= {v for c in visible for v in (c.upper(), c.lower()) if len(v) == 1}
    return visible, gelasio_chars


FONT_FILES = {
    'gelasio_bold': os.path.join(FONTS_DIR, 'Gelasio', 'static', 'Gelasio-Bold.ttf'),
    'inter_regular': os.path.join(FONTS_DIR, 'Inter', 'static', 'Inter_18pt-Regular.ttf'),
    'inter_bold': os.path.join(FONTS_DIR, 'Inter', 'static', 'Inter_18pt-Bold.ttf'),
}


def build_fonts(page_html):
    """Subset the fonts to the characters found on the page and verify that every
    visible character is present in the subsets. Raises ValueError otherwise."""
    visible, gelasio_chars = collect_page_characters(page_html)
    charset_string = ''.join(sorted(visible))

    for p in FONT_FILES.values():
        if not os.path.exists(p):
            raise FileNotFoundError(f"Required font file not found: {p}")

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
        cmap = set(TTFont(io.BytesIO(data)).getBestCmap().keys())
        return data, cmap

    results = {
        'gelasio_bold': subset_font(FONT_FILES['gelasio_bold'], keep_layout=False),
        'inter_regular': subset_font(FONT_FILES['inter_regular'], keep_layout=True),
        'inter_bold': subset_font(FONT_FILES['inter_bold'], keep_layout=True),
    }

    # Every visible character must be in both Inter subsets; every character drawn
    # in Gelasio (title and year display) must be in the Gelasio subset.
    required = {
        'inter_regular': visible,
        'inter_bold': visible,
        'gelasio_bold': gelasio_chars,
    }
    errors = []
    for key, chars in required.items():
        missing = sorted(c for c in chars if ord(c) not in results[key][1])
        if missing:
            errors.append(f"{key} subset is missing {len(missing)} character(s): "
                          + ', '.join(f"{c!r} U+{ord(c):04X}" for c in missing))
    if errors:
        raise ValueError("Font coverage check failed:\n  " + "\n  ".join(errors))

    print("Font coverage check passed (characters scanned from the finished page):")
    print(f"  Visible characters: {len(visible)} (all present in Inter Regular and Inter Bold subsets)")
    print(f"  Gelasio characters: {len(gelasio_chars)} ({''.join(sorted(gelasio_chars))}) all present")
    for key, (data, _) in results.items():
        print(f"  {key} subset size: {len(data)} bytes ({len(data)/1024:.1f} KB)")

    return {key: base64.b64encode(data).decode('ascii') for key, (data, _) in results.items()}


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
    -webkit-font-smoothing: antialiased;
}}

/* Tabular figures only where numbers need to line up; ordinary text keeps normal spacing */
.cpi-table,
.legend-step,
.slider-tick-label,
.selected-year-display,
.endpoint-tag,
.tt-num {{
    font-feature-settings: "tnum" 1;
    font-variant-numeric: tabular-nums;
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
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #8C2216;
    text-transform: uppercase;
    white-space: nowrap;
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
    font-size: 14px;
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
    font-size: 13px;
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
    font-size: 14px;
}}
.btn-text {{
    background: none;
    border: none;
    color: #8C2216;
    font-weight: 600;
    cursor: pointer;
    font-size: 14px;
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
    font-size: 14px;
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

/* Legend + table block: shrinks to the table's width (max 100%), legend left-aligned above */
.heatmap-block {{
    width: fit-content;
    max-width: 100%;
}}

/* Legend Bar (Always Shown) */
.legend-section {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-start;
    gap: 8px 12px;
    margin-bottom: 12px;
    min-height: 32px;
}}
.legend-title {{
    font-size: 13px;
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
    font-size: 13px;
    font-weight: 600;
    text-align: center;
    min-width: 62px;
    user-select: none;
}}

/* Heatmap Table Section */
.table-scroll-wrapper {{
    overflow-x: auto;
    width: fit-content;
    max-width: 100%;
    border: 1px solid #E4DCD2;
    background: #FAF8F5;
    border-radius: 2px;
    -webkit-overflow-scrolling: touch;
}}
.cpi-table {{
    /* Column widths: the 12-column view must fit at 1440px */
    --cat-w: 248px;
    --time-w: 75px;
    --summary-w: 112px;
    --row-h: 42px;
    width: max-content;
    min-width: 0;
    margin-right: auto;
    border-collapse: collapse;
    font-size: 16px;
    text-align: right;
}}
.cpi-table th {{
    background: #F3ECE4;
    color: #554E45;
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.02em;
    padding: 8px 6px;
    border-bottom: 2px solid #D8CEC1;
}}
.cpi-table th.th-cat {{
    text-align: left;
    position: sticky;
    left: 0;
    background: #F3ECE4;
    z-index: 3;
    width: var(--cat-w);
    min-width: var(--cat-w);
    max-width: var(--cat-w);
    padding-left: 12px;
    border-right: 1px solid #E4DCD2;
}}
.cpi-table th .th-sub {{
    display: block;
    font-size: 13px;
    font-weight: 400;
    letter-spacing: 0;
    color: #6C6258;
    line-height: 1.3;
}}
.cpi-table th.th-time {{
    width: var(--time-w);
    min-width: var(--time-w);
    max-width: var(--time-w);
    white-space: normal;
    line-height: 1.2;
    text-align: center;
}}
.cpi-table th.th-summary {{
    border-left: 2px solid #C4BAAC;
    background: #ECE5DC;
    color: #2D251E;
    width: var(--summary-w);
    min-width: var(--summary-w);
    max-width: var(--summary-w);
    white-space: normal;
    line-height: 1.25;
    text-align: center;
}}
.cpi-table th.th-interactive {{
    cursor: default;
}}

.cpi-table td {{
    padding: 0;
    /* Same height for every row; tall enough for a two-line name where names wrap (phones) */
    height: var(--row-h);
    vertical-align: middle;
    border-bottom: 1px solid #ECE5DC;
}}
.cell-inner {{
    padding: 8px 6px;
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
    width: var(--cat-w);
    min-width: var(--cat-w);
    max-width: var(--cat-w);
    border-right: 1px solid #E8E0D5;
}}
.cell-cat .cat-wrapper {{
    padding: 6px 12px;
    color: #2D251E;
    white-space: normal;
    line-height: 1.25;
    display: flex;
    align-items: center;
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
    width: var(--time-w);
    min-width: var(--time-w);
    max-width: var(--time-w);
}}
/* Few time columns (6 or fewer): let them widen */
@media (min-width: 641px) {{
    .cpi-table.few-cols {{
        --time-w: 120px;
    }}
}}

/* Fixed Colour Ramp Classes (WCAG AA Compliant >= 4.5:1) */
.c-neg   {{ background-color: #D2E4F4; color: #1F2421; }}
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
    width: var(--summary-w);
    min-width: var(--summary-w);
    max-width: var(--summary-w);
}}
.summary-val {{
    font-weight: 700;
    font-size: 16px;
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
    font-size: 14px;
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
    font-size: 14px;
    line-height: 1.55;
    color: #7A7065;
}}
.dashboard-footer p {{
    margin-bottom: 10px;
}}
.dashboard-footer p:last-child {{
    margin-bottom: 0;
}}
.dashboard-footer .footer-heading {{
    font-weight: 700;
    color: #554F47;
    margin-bottom: 4px;
}}
.dashboard-footer a {{
    color: #8C2216;
    text-decoration: underline;
    text-decoration-thickness: 1px;
    text-underline-offset: 2px;
}}
.dashboard-footer a:hover {{
    color: #BA2616;
    text-decoration-thickness: 2px;
}}
.dashboard-footer a:focus-visible {{
    outline: 2px solid #BA2616;
    outline-offset: 2px;
    border-radius: 2px;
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
    .slider-header {{
        flex-wrap: wrap;
        row-gap: 2px;
    }}
    .endpoint-tag {{
        font-size: 13px;
    }}
    .slider-tick-label {{
        font-size: 13px;
    }}
    .legend-section {{
        gap: 8px;
    }}
    .legend-bar {{
        flex-wrap: wrap;
    }}
    .legend-step {{
        font-size: 13px;
        min-width: 54px;
        padding: 3px 6px;
    }}
    .cpi-table {{
        --cat-w: 136px;
        --time-w: 76px;
        --summary-w: 104px;
        --row-h: 46px;
    }}
    .cpi-table th {{
        font-size: 13px;
    }}
    .cpi-table th.th-cat {{
        padding-left: 6px;
    }}
    .cell-cat .cat-wrapper {{
        padding: 6px 6px;
        font-size: 13px;
        line-height: 1.2;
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
      <div class="heatmap-block">
        <div class="legend-section" id="legend-section">
            <div class="legend-title" id="legend-title">Average price change per year</div>
            <div class="legend-bar" id="legend-bar">
                <div class="legend-step c-neg"><span class="legend-label">&lt;0%</span></div>
                <div class="legend-step c-grey"><span class="legend-label">0%</span></div>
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
      </div>

        <div id="info-banner-container"></div>

        <div class="table-notes-container" id="table-notes-container">
            <!-- Dynamic notes: subyear footnote, overlap note, pre-1983 note -->
        </div>
    </section>

    <footer class="dashboard-footer" id="footer-text">
        <p class="footer-heading">Notes:</p>
        <p>An index of 100 is the average price level in 2024. All Items combines the categories according to how much households spend on each, so the largest categories (Housing &amp; Utilities, Food and Transport) count for the most. Long-run comparisons are approximate, as the basket of goods and services is updated every five years.</p>
        <p>Contains information from <a href="https://data.gov.sg/datasets/d_bdaff844e3ef89d39fceb962ff8f0791/view" target="_blank" rel="noopener noreferrer">Consumer Price Index (CPI), 2024 As Base Year, Monthly</a>, accessed on 23 November 2026 from the Singapore Department of Statistics via data.gov.sg, which is made available under the terms of the <a href="https://data.gov.sg/open-data-licence" target="_blank" rel="noopener noreferrer">Singapore Open Data Licence version 1.0</a>.</p>
        <p>Made by Ryan Tan with assistance from Claude Code. Code and design notes on GitHub.</p>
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
    // Short display labels (rows and chips); tooltips keep the official names.
    const displayLabel = (cat) => (cpiPayload.displayLabels && cpiPayload.displayLabels[cat]) || cat;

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

        // On narrow screens, hide labels that would collide with a neighbour.
        // The first and last labels are always kept; others are dropped right to left.
        const labels = [...sliderTicksContainer.children];
        const minGap = 6;
        let rightEdge = labels.length ? labels[labels.length - 1].getBoundingClientRect().left : 0;
        for (let i = labels.length - 2; i >= 1; i--) {{
            const r = labels[i].getBoundingClientRect();
            if (r.right + minGap > rightEdge) {{
                labels[i].remove();
            }} else {{
                rightEdge = r.left;
            }}
        }}
    }}
    window.addEventListener('resize', renderSliderTicks);

    // -------------------------------------------------------------
    // TOOLTIP FLOATING SYSTEM (NEVER CLIPPED)
    // -------------------------------------------------------------
    function showTooltip(targetEl) {{
        const l1 = targetEl.getAttribute('data-tt-l1');
        const l2 = targetEl.getAttribute('data-tt-l2');
        const l3 = targetEl.getAttribute('data-tt-l3');
        if (!l1) return;

        // CPI index values (two decimals) in line 3 use tabular figures
        const l3Html = l3.replace(/\\d+\\.\\d{{2}}/g, (m) => `<span class="tt-num">${{m}}</span>`);
        globalTooltip.innerHTML = `
            <div class="tt-line1">${{l1}}</div>
            <div class="tt-line2">${{l2}}</div>
            <div class="tt-line3">${{l3Html}}</div>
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

    // Global listeners. Hover open/close applies to mouse input only; touch and pen
    // use the click handler below, so a tapped tooltip stays open until a tap elsewhere.
    document.addEventListener('pointerover', (e) => {{
        if (e.pointerType !== 'mouse') return;
        const trigger = e.target.closest('[data-tt-l1]');
        if (trigger) {{
            showTooltip(trigger);
        }}
    }});
    document.addEventListener('pointerout', (e) => {{
        if (e.pointerType !== 'mouse') return;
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
            col.label = `${{col.startYear}}–${{col.endYear}}${{col.isSubyear ? '*' : ''}}`;
            col.headerHtml = `${{col.startYear}}–<br>${{col.endYear}}${{col.isSubyear ? '*' : ''}}`;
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

    // Display only: negative values use a true minus sign (U+2212, not a hyphen) so
    // negative and positive values have the same width. Colour steps are chosen from the number, not this string.
    function formatPercent(pctVal) {{
        const rounded = roundToOneDecimal(pctVal);
        if (Math.abs(rounded) < 0.05) return '0.0%';
        const sign = rounded > 0 ? '+' : '\\u2212';
        return `${{sign}}${{Math.abs(rounded).toFixed(1)}}%`;
    }}

    function getColorClass(rate) {{
        const pct = rate * 100;
        const rounded = roundToOneDecimal(pct);
        if (rounded < 0.0) return 'c-neg';   // displays as minus 0.1% or lower
        if (rounded === 0.0) return 'c-grey'; // displays as 0.0%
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
                <span class="chip-text">${{displayLabel(cat)}}</span>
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
        let theadHtml = `<th class="th-cat" scope="col">Category<span class="th-sub">ranked by total change</span></th>`;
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
        document.getElementById('heatmap-table').classList.toggle('few-cols', columns.length <= 6);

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
            trHtml += `<td class="cell-cat"><div class="cat-wrapper">${{displayLabel(cat)}}</div></td>`;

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

    return html_template

if __name__ == '__main__':
    print("Executing offline CPI data preparation and dashboard generation...")
    payload = prepare_cpi_data()
    # Pass 1: render the page without fonts, scan it for characters, subset fonts.
    draft_html = generate_index_html(payload, {k: '' for k in FONT_FILES})
    fonts = build_fonts(draft_html)
    # Pass 2: render the final page with the fonts embedded.
    page_html = generate_index_html(payload, fonts)
    if collect_page_characters(page_html) != collect_page_characters(draft_html):
        raise RuntimeError("Visible characters changed between the draft and final page.")
    with open(INDEX_HTML_PATH, 'w', encoding='utf-8') as f:
        f.write(page_html)
    print(f"Generated standalone dashboard: {INDEX_HTML_PATH} ({os.path.getsize(INDEX_HTML_PATH)} bytes)")
    print("Done! Dashboard generated successfully.")
