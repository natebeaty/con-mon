"""
Forgiving date parsing for the admin quick-add form, e.g.
"nov 13, 2027", "11/13/27", "Saturday, Nov 13 2027", "Nov 13-14, 2027",
"Nov 30 - Dec 1, 2027", "2027-11-13". Missing years are inferred.
"""
from datetime import date, datetime
from dateutil import parser
import re

MONTH_RE = re.compile(r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?', re.I)
YEAR_RE = re.compile(r'\b(\d{4})\b')
RANGE_SEP_RE = re.compile(r'\s+(?:-|to|thru|through|until)\s+|\s*[–—]\s*', re.I)
TIGHT_RANGE_RE = re.compile(r'^(.*?\d{1,2}(?:st|nd|rd|th)?)\s*-\s*(\d{1,2}\b.*|[a-z].*)$', re.I)


def _parse_one(text, anchor, mode):
    """
    Parse a single date. If the year is missing:
    mode 'next'     -> first occurrence on/after anchor
    mode 'previous' -> last occurrence on/before anchor
    """
    try:
        a = parser.parse(text, default=datetime(2000, 1, 1))
        b = parser.parse(text, default=datetime(2004, 2, 2))
    except (ValueError, OverflowError):
        raise ValueError("Couldn't read that date")
    if a.month != b.month or a.day != b.day:
        raise ValueError('Needs a month and day')
    if a.year == b.year:
        return a.date()

    candidates = []
    for year in range(anchor.year - 4, anchor.year + 5):
        try:
            candidates.append(date(year, a.month, a.day))
        except ValueError:  # feb 29 in a non-leap year
            pass
    if mode == 'next':
        return min(d for d in candidates if d >= anchor)
    return max(d for d in candidates if d <= anchor)


def _split_range(text):
    parts = RANGE_SEP_RE.split(text, maxsplit=1)
    if len(parts) == 1:
        m = TIGHT_RANGE_RE.match(text)
        # only "Nov 13-14" style, never numeric dates like 2027-11-13 or 11-13-2027
        if m and MONTH_RE.search(m.group(1)):
            parts = [m.group(1), m.group(2)]
    return [p.strip(' ,') for p in parts]


def parse_human_date(text, anchor=None, mode='next'):
    """
    Returns (date, range_end_or_None). Raises ValueError with a friendly message.
    """
    anchor = anchor or date.today()
    text = (text or '').strip()
    if not text:
        raise ValueError('Empty')

    parts = _split_range(text)
    if len(parts) == 1:
        return _parse_one(text, anchor, mode), None

    left, right = parts
    left_month = MONTH_RE.search(left)
    # "Nov 13-14" -> right side borrows the month
    if left_month and not MONTH_RE.search(right):
        right = '%s %s' % (left_month.group(0), right)
    # "Nov 13 - Nov 14, 2027" -> left side borrows the year
    borrowed_year = False
    right_year = YEAR_RE.search(right)
    if right_year and not YEAR_RE.search(left):
        left = '%s %s' % (left, right_year.group(1))
        borrowed_year = True

    start = _parse_one(left, anchor, mode)
    end = _parse_one(right, start, 'next')
    # "Dec 30 - Jan 2, 2028" -> start is in the previous year
    if borrowed_year and end < start and start.month > end.month:
        start = start.replace(year=start.year - 1)
    if end < start:
        raise ValueError('End of range is before the start')
    return start, (end if end != start else None)


DATE_FIELDS = ('start_date', 'end_date', 'registration_opens', 'registration_closes')


def interpret_condate_dates(values, today=None):
    """
    Interpret the quick-add form's free-text date fields together.
    Returns (dates, errors), both dicts keyed by field name.
    A range typed into start_date fills end_date if that was left blank.
    """
    today = today or date.today()
    dates, errors = {}, {}
    text = {f: (values.get(f) or '').strip() for f in DATE_FIELDS}

    if not text['start_date']:
        errors['start_date'] = 'Start date is required'
    else:
        try:
            dates['start_date'], range_end = parse_human_date(text['start_date'], anchor=today, mode='next')
            if range_end and not text['end_date']:
                dates['end_date'] = range_end
        except ValueError as e:
            errors['start_date'] = str(e)

    # missing years: end date falls on/after the start, registration dates on/before it
    anchor = dates.get('start_date', today)
    modes = {'end_date': 'next', 'registration_opens': 'previous', 'registration_closes': 'previous'}
    for field in DATE_FIELDS[1:]:
        if not text[field]:
            continue
        try:
            dates[field], _ = parse_human_date(text[field], anchor=anchor, mode=modes[field])
        except ValueError as e:
            errors[field] = str(e)

    if 'start_date' in dates and 'end_date' in dates and dates['end_date'] < dates['start_date']:
        errors['end_date'] = 'End date is before the start date'
    if 'registration_opens' in dates and 'registration_closes' in dates and dates['registration_closes'] < dates['registration_opens']:
        errors['registration_closes'] = 'Registration closes before it opens'

    return dates, errors
