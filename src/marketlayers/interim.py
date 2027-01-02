import re
from calendar import month_abbr, monthrange
from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from itertools import chain, groupby, pairwise, takewhile

from lxml import etree

from .metrics import revenue
from .models import quarter_span, quarter_start, reconciles
from .reader import (
    _DA_ROW,
    ACTIVITY_RESULT,
    ASSET_PURCHASE,
    BEFORE_CREDIT_LOSSES,
    BORROWING_TOTAL,
    CAPEX_LABELS,
    CAPITAL_IMPROVEMENTS,
    CASH_PARTS,
    CASH_TOTAL,
    CASH_WITH_RESTRICTIONS,
    COST_LABELS,
    CURRENT_LOANS,
    DA_LABELS,
    DASHES,
    DEPRECIATION_PARTS,
    EXCLUDED_SPENDING,
    EXPENSE_LINE,
    FINANCE_LABELS,
    LOAN_ROW,
    NET_SALES,
    OPERATING_EXPENSES,
    PROJECT_SPENDING,
    SALES_LINE,
    WITH_OTHER_INCOME,
    _Context,
    _da_quality,
    _fields,
    _MissingFilingPeriod,
    _report,
    borrowing_field,
    combined_debt,
    cost_label,
    preferred,
    read_report,
    select_operating_cash_flow,
    share_scale,
)

_INCOME = _fields(
    **DA_LABELS,
    **FINANCE_LABELS,
    revenue=rf"{NET_SALES}|(?:total )?operating (?:revenues?(?: \(arising from contracts with customers\))?|sales)|gross revenues?|(?:total|operating) revenues? and (?:other )?income|revenues? from (?:product sales|products and services|(?:\w+ )?operations)|(?:total )?sales revenues?|turnover",
    **COST_LABELS,
    gross_profit=r"(?:total )?gross (?:profit|loss)(?: from continuing operations)?",
    ebit=r"(?:(?:adjusted|normali[sz]ed) )?ebit|(?:profit|income|loss) from operations \(ebit\)",
    ebitda=r"(?:(?:adjusted|normali[sz]ed) )?ebitda",
    operating_income=r"(?:net )?operating (?:profit|income|loss|earnings)(?: from continuing operations| \(ebit\))?|(?:income|profit|loss|earnings|results?) from operat(?:ions|ing activities)"
    r"|(?:income|profit|earnings|loss) before (?:net )?financ(?:e|ial|ing) (?:costs?|items?|income|expenses?)(?: \(expenses?\))?(?: results of equity-accounted investments)? and (?:income )?tax(?:es)?(?: \(ebit\))?",
    operating_expenses=OPERATING_EXPENSES,
    net_interest_income="net interest income|net interest similar income and expenses",
    noninterest_income="non.?interest income",
    interest_income=r"interest income",
    interest_expense=r"interest expense",
    interest_income_expense_net=r"(?:net interest expense|interest expense (?:net|\(net\)))",
    pretax_income=r"(?:(?:net|operating) )?(?:profit|earnings|income|loss)(?: from (?:continuing )?operations)? before (?:income (?:and \w+ )?)?tax(?:es|ation)?(?: from continuing operations| and non.?controlling interests?| expense| recovery(?: \(expense\))?| \(expense\) recovery)?",
    income_tax=r"income tax(?:es| expense)?",
    continuing_income=r"(?:net )?(?:income|profit|loss|earnings)(?: after tax| for the period)? from continu(?:ing|ed) operations|continu(?:ed|ing) operations net (?:income|loss)",
    consolidated_net_income=(
        r"(?:(?:consolidated|total) )?net (?:income|loss|earnings|profit)|earnings"
        r"|total (?:profit|loss) for the period \(continuing and discontinued\)"
        r"|(?:net income|(?:net )?(?:profit|loss)) after (?:income )?tax(?:es)?"
        r"|(?:net )?(?:income and comprehensive income|loss and comprehensive loss|earnings and comprehensive earnings)"
    ),
    common_income=r"common shareholders['’] net (?:income|loss|earnings)|(?:net )?(?:income|loss|profit|earnings) attributable to (?:common|ordinary) share(?:s|holders)",
    parent_net_income=r"net majority income|shareholders['’] net income|(?:net )?(?:profit|income|loss|earnings) attribut(?:able|ed) to (?!.*(?:non.?controlling|minority|ordinary|common|preferred|other equity|hybrid|perpetual)).+|(?:attributable to )?(?:(?:equity )?owners|equity (?:share)?holders) of (?:the )?(?:parent(?: company)?|company)",
    noncontrolling_income=r"net minority income|(?:(?:net )?(?:income|profit|loss|earnings) attribut(?:able|ed) to )?non.?controlling interests?(?: shareholders)?",
    basic_eps=r"basic (?:net )?(?:earnings|income|loss) per (?:ordinary |common )?share",
    diluted_eps=r"diluted (?:net )?(?:earnings|income|loss) per (?:ordinary |common )?share|eps (?:[-–—\x96\x97] )?diluted",
    declared_dividend_per_share=r"dividends? per (?:common|ordinary) share declared",
)

_LIABILITY_GROUP = re.compile(r"(?:total )?((?:non-? ?)?current liabilities)")
_NCI = r"(?:attributable to )?non.?controlling (?:interests?|shareholders['’]?)"
_DEBT = {
    "short_term_borrowings": r"short.term (?:bank )?(?:borrowings?|loans?|debts?)|bank indebtedness",
    "other_short_term_borrowings": r"other short.term borrowings",
    "finance_leases": r"finance leases|finance lease liabilities",
    "current_finance_leases": r"current obligations related to finance leases|finance lease liabilities current(?: portion)?",
    "noncurrent_finance_leases": r"long.term obligations related to finance leases|finance lease liabilities non[- ]?current",
    "current_maturities": r"long.term (?:debt|borrowings) due within (?:one|1) year|current install?ments? of long.term debt",
    "total_debt": r"total (?:borrowings|debt)",
    "long_term_borrowings": r"(?:total )?long.term debt \(including current portion\)",
    "combined_current": CURRENT_LOANS,
    "debt_noncurrent": r"long.term (?:loans?|borrowings|debt) net of current (?:portion|maturities)",
}
_BALANCE = _fields(
    total_assets="total assets",
    current_assets="(?:total )?current assets",
    total_liabilities="(?:total |current and non[- ]?current )?liabilities",
    current_liabilities="(?:total )?current liabilities",
    working_capital="working capital",
    cash_and_equivalents=CASH_TOTAL,
    cash_including_restricted=CASH_WITH_RESTRICTIONS,
    cash="cash",
    cash_equivalents="cash equivalents",
    goodwill="goodwill",
    goodwill_and_intangibles="goodwill and (?:other )?intangible assets",
    other_intangibles="(?:other )?intangible assets(?: net)?",
    preferred_equity="(?:preferred|preference) shares",
    parent_equity=r"(?:total )?(?:(?:parent )?company |common )?(?:stock|share)holder(?:s['’]?|['’]s) equity(?: \(deficit\))?|(?:total )?equity attributable to (?!non).+|attributable to (?:the )?(?:shareholders|owners) of .+|controlling interests|net equity|total partners['’]? capital",
    consolidated_equity="(?:total (?:net )?)?equity|total net assets",
    noncontrolling_equity=_NCI + r"|minority interests?",
    **_DEBT,
    due_liabilities=r"current portion of long.term liabilities|long.term liabilities - current portion",
)


_CASH = _fields(
    **DA_LABELS,
    **CAPEX_LABELS,
    cash_including_restricted=rf"{CASH_WITH_RESTRICTIONS} (?:at )?(?:the )?end of (?:the )?(?:period|quarter|year)",
    period_end_cash=r"(?:[a-z][.)] )?(?:(?:total|net) )?cash(?: and (?:cash )?equivalents)? (?:[-–—] )?(?:(?:at )?(?:the )?end of (?:the )?(?:period|quarter|year)|ending balance)",
    dividends_paid=r"(?:(?:cash )?dividends? paid|payments? (?:of|for) dividends|dividend payments)(?: to (?:share|stock)holders| on common and preferred shares)?",
    common_dividends_paid=r"(?:cash )?dividends? (?:paid to (?:common|ordinary) shareholders|(?:(?:paid )?on|paid to holders of) (?:common|ordinary) shares)",
    preferred_dividends_paid=r"(?:cash )?dividends? (?:paid )?on (?:preferred|preference) shares",
    operating_cash_flow=(
        r"(?:[a-z][.)] )?(?:total )?(?:net )?cash(?: flows?(?: of (?:continuing|discontinued) operations)?| (?:in|out)flows?(?:/\(outflows?\))?)? "
        r"(?:(?:provided (?:\(used\) )?|generated |used )(?:by|from|in)|from(?:/\(used\) in)?) "
        r"(?:(?:continuing|discontinued) )?operati(?:ng|on) activities"
        r"(?: (?:of|from|[-–—]) (?:continuing|discontinued) operations)?"
        r"|(?:in|out)flows? from operating activities|(?:net )?cash provided by operations|(?:net )?operating cash flows?(?: attributable to discontinued operations)?|(?:total )?operating activities"
    ),
    free_cash_flow=r"free cash flow(?: \(non-(?:u\.s\. )?gaap(?: measure)?\))?",
    asset_purchase=ASSET_PURCHASE,
)

_MAGNITUDES = {
    *FINANCE_LABELS,
    *CAPEX_LABELS,
    *DA_LABELS,
    *COST_LABELS,
    "asset_purchase",
    "income_tax",
    "interest_expense",
    "operating_expenses",
    "dividends_paid",
    "common_dividends_paid",
    "preferred_dividends_paid",
    "total_liabilities",
    "current_liabilities",
    *_DEBT,
    "due_liabilities",
}

_TITLES = re.compile(
    r"(?P<balance>balance sheets?|statements? of financial position)"
    r"|(?P<equity>statements? of changes in (?:equity|partners['’\x92]? capital))"
    r"|(?P<cash>to free cash flow|cash ?flows?(?: statements?|(?= data\b))|statements? of cash ?flows?)"
    r"|(?P<income>(?:income|earnings) statements?|statements? of (?:(?:comprehensive|net) )?(?:\(loss\) )?(?:operations?|income|earnings|profit|loss))"
)
_NON_GROUP = re.compile(
    r"\b(?:segment(?:s|ation|al)?|guarantors?|obligors?|vies?|variable interest entit(?:y|ies)|stand[- ]?alone|unconsolidated|parent company)\b"
)
_CURRENCIES = {
    "hk$": "HKD",
    "a$": "AUD",
    "us$": "USD",
    "us dollars": "USD",
    "u.s. dollars": "USD",
    "united states dollars": "USD",
    "united states dollar": "USD",
    "rmb": "CNY",
    "renminbi": "CNY",
    "new taiwan dollars": "TWD",
    "nt$": "TWD",
    "canadian dollars": "CAD",
    "canadian $": "CAD",
    "cdn": "CAD",
    "c$": "CAD",
    "€": "EUR",
    "euros": "EUR",
    "£": "GBP",
    "yen": "JPY",
    "₹": "INR",
    "brazilian reais": "BRL",
    "r$": "BRL",
    "swiss francs": "CHF",
    "norwegian kroner": "NOK",
    "australian dollars": "AUD",
    "korean won": "KRW",
}
_CODES = (
    "aed|afn|amd|ang|aoa|ars|aud|awg|azn|bbd|bdt|bgn|bhd|bif|bmd|bnd|brl|bsd|btn|bwp|byn|bzd|"
    "cad|cdf|chf|clp|cny|crc|cuc|czk|djf|dkk|dop|dzd|egp|ern|etb|eur|fjd|fkp|gbp|ghs|gip|gnf|gtq|gyd|"
    "hkd|hnl|hrk|htg|huf|idr|ils|inr|iqd|irr|isk|jmd|jod|jpy|kes|kgs|khr|kmf|kpw|krw|kwd|kyd|kzt|"
    "lak|lbp|lkr|lrd|lsl|lyd|mdl|mga|mkd|mmk|mnt|mru|mur|mvr|mwk|mxn|myr|mzn|nad|ngn|nio|nok|npr|nzd|"
    "omr|pab|pgk|php|pkr|pln|pyg|qar|ron|rsd|rwf|sar|sbd|scr|sdg|sek|sgd|shp|sle|sll|srd|ssp|"
    "stn|svc|syp|szl|thb|tjs|tmt|tnd|ttd|twd|tzs|uah|ugx|usd|uyu|uzs|ved|ves|vnd|vuv|wst|"
    "xaf|xcd|xcg|xof|xpf|xdr|yer|zar|zmw|zwg|zwl"
)
_MONEY = re.compile(
    r"(?<![a-z])(?:"
    + "|".join(map(re.escape, _CURRENCIES))
    + "|"
    + _CODES
    + r")(?=(?:m|bn)?(?:[^a-z]|$))"
)
_AMBIGUOUS_MONEY = "all|bam|bob|cop|cup|gel|mad|mop|pen|rub|sos|top|try|won"
_SCALE = re.compile(
    r"(?P<thousand>thousand|['’]000|\b000['’]?s\b)|(?P<crore>crore)|"
    r"(?P<billion>billion|(?:[$€£]|usd|eur|gbp)\s*bn\b)|\bm\$|million|(?:[$€£]|usd|eur|gbp)\s*m\b"
)
_EXPLICIT_SCALE = r"thousands?|['’]000|\b000['’]?s\b|millions?|billions?|crores?"
_EXPLICIT_MONEY = re.compile(
    rf"\b({_AMBIGUOUS_MONEY})\b[\s(]*(?:in\s+)?(?:{_EXPLICIT_SCALE})"
    rf"|(?:{_EXPLICIT_SCALE})\s+(?:of\s+)?({_AMBIGUOUS_MONEY})\b"
)
_NUMBER = re.compile(
    r"(?:[($€£¥\s]*)([-–−]?\s*(?:\d{1,3}(?:[ ,]\d ?\d ?\d)+|\d+)(?:\.\d+)?)(?: ?\))?"
)
_NUMERIC = str.maketrans("–−", "--", ", ")
_CLOSING_SHARES = re.compile(
    r"(?:period.end basic |total )?(?:number of )?(?:\$\d+(?:\.\d+)? )?(?:common |ordinary )?"
    r"shares (?:(?:issued and )?outstanding|in issue)(?: at end of period| after deducting own shares held)?"
    r"(?: \((?:in )?(?:thousands|millions)(?: of shares)?\)(?: [a-z])?| excluding own shares)"
    r"|number of outstanding (?:common |ordinary )?shares at the end"
)


@lru_cache(maxsize=512)
def currency_codes(text):
    codes = _MONEY.findall(text)
    codes.extend(a or b for a, b in _EXPLICIT_MONEY.findall(text))
    label = text.strip(" ()[]")
    if re.fullmatch(_AMBIGUOUS_MONEY, label):
        codes.append(label)
    return frozenset(
        _CURRENCIES.get(x, "KRW" if x == "won" else x.upper()) for x in codes
    )


_ROWS = etree.XPath("./tr|./tbody/tr|./thead/tr")


def _rows(table):
    rows = _ROWS(table)
    if len(rows) < 2:
        return
    spans = {}
    for index, row in enumerate(rows):
        col = 0
        cells = []
        for cell in row.iterchildren("td", "th"):
            while col in spans and spans[col][0] > index:
                col = spans[col][1]
            span = cell.get("colspan")
            stop = col + (
                int(span)
                if span and span.isdecimal() and len(span) < 5 and int(span) > 0
                else 1
            )
            height = cell.get("rowspan")
            if height and height.isdecimal() and len(height) < 5 and int(height) > 1:
                spans[col] = (index + int(height), stop)
            raw = " ".join(cell.itertext()) if len(cell) else cell.text
            if raw:
                text = " ".join(
                    raw.lower()
                    .replace("\u200b", "")
                    .replace("\x80", "€")
                    .replace("\x91", "‘")
                    .replace("\x92", "’")
                    .split()
                )
                if text:
                    cells.append((col, stop, text))
            col = stop
        if cells:
            yield cells


_MONTHS = {name.lower(): n for n, name in enumerate(month_abbr) if n}
_MONTH = rf"({'|'.join(_MONTHS)})[a-z]*"
_DAY = re.compile(rf"\b{_MONTH}\.?\s*(\d{{1,2}})\b|\b(?:at)?(\d{{1,2}})\s*{_MONTH}\b")


_OTHER_COLUMN = re.compile(
    r"%|change|(?<!retrospectively )adjusted|pro forma|segment|constant currency|\bvs\b"
)


DISCOVERY_DAYS = 86
_DURATION = re.compile(
    r"\b(three|six|nine|twelve|3|6|9|12)\s*[- ]?months?\b|\b(quarter|half[- ]year|first half)\b"
)


def _months(match):
    if match[2]:
        return 3 if match[2] == "quarter" else 6
    return {"three": 3, "six": 6, "nine": 9, "twelve": 12}.get(match[1]) or int(
        match[1]
    )


@lru_cache(maxsize=512)
def _column(header, start, end, instant, shared_day):
    header = re.sub(
        r"\b(?:three|3)(?:[ -]months?)? (?:and|&) (?:six|nine|6|9)[ -]months?\b",
        "",
        header,
    )
    header = re.sub(r"\b(q[1-4]|[1-4]q|[369]m|h1|1h)['’]?(\d\d)\b", r"\1 20\2", header)
    header = re.sub(
        r"(?<!\d{4}[./-]\d\d)(?<=\d)[./-](\d\d)\b(?![./-]\d)", r" 20\1", header
    )
    header = re.sub(r"\b(\d\d?)-([a-z]{3})-(\d\d)\b", r"\1 \2 20\3", header)
    header = re.sub(r"\b(?:20 |2[, ]0)(\d\d)\b", r"20\1", header)
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", header))
    weekly = start is not None and (
        start.day != 1 or end.day != monthrange(end.year, end.month)[1]
    )
    fiscal_label = re.search(r"\b(?:fy|reported f)(\d\d)\b", header)
    if fiscal_label:
        if not start or weekly or years and years != {str(end.year)}:
            return
        year = 2000 + int(fiscal_label[1])
        if 1 < start.month <= end.month:
            year -= 1
    elif len(years) == 1:
        year = int(years.pop())
    else:
        return
    if _OTHER_COLUMN.search(header):
        return
    if start and start.month == 1 and not (weekly or instant):
        label = re.fullmatch(
            r"(?:quarterly results )?(?:q([1-4])|([1-4])q) 20\d\d", header.strip()
        )
        if label:
            month = 3 * int(label[1] or label[2])
            day = date(year, month, monthrange(year, month)[1])
            return (date(year, month - 2, 1), day) if day <= end else None
    dates = {(_MONTHS[a or d], int(b or c)) for a, b, c, d in _DAY.findall(header)}
    for a, b in re.findall(r"\b(\d{1,2})[./-](\d{1,2})\b", header):
        dates.update(((int(a), int(b)), (int(b), int(a))))
    if not dates:
        if (
            start
            and not weekly
            and (match := re.search(rf"\bended {_MONTH}\.? {year}\b", header))
        ):
            month = _MONTHS[match[1]]
            dates.add((month, monthrange(year, month)[1]))
        elif shared_day and not re.search(r"\b[a-z]{3}[-–][a-z]{3}\b", header):
            dates.add(shared_day)
    if start is None:
        if len(dates) != 1:
            return
        month, day = dates.pop()
        if not 1 <= month <= 12 or day != monthrange(year, month)[1]:
            return
        close = date(year, month, day)
        if end and close > end:
            return
        if instant:
            return None, close
        spans = {_months(m) for m in _DURATION.finditer(header)}
        if end is None and re.search(r"\byears? ended\b", header):
            spans.add(12)
        if len(spans) == 1:
            months = spans.pop()
            if months < 12 or end is None:
                return quarter_start(close, months // 3), close
        return
    prior = (
        end - timedelta(weeks=52)
        if weekly
        else date(end.year - 1, end.month, monthrange(end.year - 1, end.month)[1])
    )
    reported = [
        date(year, m, d)
        for m, d in dates
        if 1 <= m <= 12 and 1 <= d <= monthrange(year, m)[1]
    ]
    for lag, expected in enumerate((end, prior)):
        if not dates and expected.year == year:
            day = expected
            break
        matches = [value for value in reported if abs((value - expected).days) <= 7]
        if len(matches) == 1:
            day = matches[0]
            break
    else:
        if weekly or instant or len(reported) != 1:
            return
        day = reported[0]
        if (
            day < end
            and (end.month - day.month) % 3 == 0
            and day.day == monthrange(day.year, day.month)[1]
            and re.search(r"\b(?:three|3)[ -]months?\b", header)
        ):
            return quarter_start(day), day
        return
    q = round(((end - start).days + 1) / 91)
    if weekly:
        quarter = expected - timedelta(days=90)
        fiscal = start - timedelta(weeks=52 * lag)
    else:
        quarter = quarter_start(expected)
        fiscal = start.replace(year=start.year - lag)
    month = expected.strftime("%b").lower()
    if instant:
        return (None, day) if dates else None
    count = q * 3
    if dates and re.search(r"\b(?:year[- ]to[- ]date|ytd|up to)\b", header):
        return fiscal, day
    if span := re.search(r"\b(two|three|2|3) quarters\b", header):
        length = 2 if span[1] in {"two", "2"} else 3
        return (fiscal, day) if dates and q == length else None
    if q == 2 and re.search(r"\b(?:half[- ]year|h1|1h)\b", header):
        return fiscal, day
    if fiscal_label and (label := re.search(r"\bq([1-4])\b", header)):
        return (quarter, day) if int(label[1]) == q else None
    if start.month == 1 and not weekly:
        months = ("three", "six", "nine")[q - 1]
        if re.search(
            rf"\b(?:q1\s*[-–]\s*q{q}|{count}\s*m(?:onths)?|{months} months? {year})\b",
            header,
        ):
            return fiscal, day
        if re.search(
            rf"\b(?:q{q}|{q}q|{('first', 'second', 'third')[q - 1]} quarter|{q}\s*{('st', 'nd', 'rd')[q - 1]} quarter)\b",
            header,
        ) and not re.search(r"q1\s*[-–]", header):
            return quarter, day
    for first in (quarter, fiscal):
        if re.search(rf"\b{first.strftime('%b').lower()}[-–]{month}\b", header):
            return first, day
    if not dates:
        return
    if duration := _DURATION.search(header):
        n = _months(duration)
        if n == 3:
            return quarter, day
        if n == count:
            return fiscal, day
    elif (
        q == 1
        and re.search(r"\bperiods? ended\b", header)
        and not re.search(r"\b(?:days?|weeks?|months?|years?|q[234]|[234]q)\b", header)
    ):
        return fiscal, day


def _align(heads, row):
    years = [
        i
        for i, (_, _, text) in enumerate(heads)
        if re.fullmatch(
            r"20\d\d(?: (?:revised|restated|reclassified))?(?: \(\d+\))?", text
        )
    ]
    if not years:
        years = [
            i
            for i, (_, _, x) in enumerate(heads)
            if _DAY.search(x) and re.search(r"\b20\d\d\b", x)
        ]
        if len(years) != 2:
            return
        values = [b for _, b, x in row if _NUMBER.fullmatch(x)]
        if len(values) != 2 or values[0] <= heads[years[0]][1]:
            return
        shift = values[0] - heads[years[0]][1]
        if values[1] - heads[years[1]][1] != shift:
            return
        for i in years:
            a, b, x = heads[i]
            heads[i] = a + shift, b + shift, x
    days = [
        (a, b)
        for a, b, text in heads
        if re.fullmatch(r"(?:\d\d [a-z]+|[a-z]+ \d\d)", text)
    ]
    if len(days) == len(years):
        for index, (a, b) in zip(years, days, strict=True):
            heads[index] = (a, b, heads[index][2])
    spans = [
        i
        for i, (_, _, text) in enumerate(heads)
        if re.search(r"months? (?:periods? )?ended|quarter ended", text)
    ]
    if not spans or len(years) < 2:
        return
    size, extra = divmod(len(years), len(spans))
    labels = [heads[i][2] for i in years]
    if extra or labels != labels[:size] * len(spans):
        return
    for i, index in enumerate(spans):
        first = years[i * size]
        last = years[(i + 1) * size - 1]
        a, b, text = heads[index]
        if len(spans) == 1:
            if a and size == 2 and labels[0] != labels[1]:
                heads[index] = min(a, heads[first][0]), max(b, heads[last][1]), text
        else:
            heads[index] = heads[first][0], heads[last][1], text


def _balance_groups(body, heading):
    def amounts(row):
        return [x for _, _, x in row if _NUMBER.fullmatch(x)]

    groups = []
    assets = None
    subtotal = None
    for i, cells in enumerate(body):
        if cells[0][2] == "total assets":
            assets = amounts(cells)
        if len(cells) > 1 and (group := _LIABILITY_GROUP.fullmatch(cells[0][2])):
            groups.append(group[1])
        if not cells[0][0] or any(re.search("[a-z]", x) for _, _, x in cells):
            continue
        following = body[i + 1] if i + 1 < len(body) else []
        before_liabilities = len(following) == 1 and following[0][2].startswith(
            "liabilities"
        )
        end_of_assets = (
            not following
            and subtotal is not None
            and "current assets" in heading
            and not groups
        )
        if assets is None and (before_liabilities or end_of_assets):
            assets = amounts(cells)
            body[i] = [(0, 1, "total assets"), *cells]
        elif (
            assets
            and amounts(cells) != assets
            and (
                amounts(following) == assets
                and not following[0][2].startswith("total equity and")
                or i
                and "controlling interest" in body[i - 1][0][2]
            )
        ):
            body[i] = [(0, 1, "total equity"), *cells]
        else:
            if subtotal == i - 2 and "held for sale" in body[i - 1][0][2]:
                body[subtotal].insert(0, (0, 1, "subtotal"))
            subtotal = i
    return groups


def _month_end(heads, start, end):
    if start.day != 1 or end.day != monthrange(end.year, end.month)[1]:
        return
    offsets = {}
    for i, (a, b, x) in enumerate(heads):
        match = re.fullmatch(
            rf"(?:as (?:at|of) )?{_MONTH}[ -]?((?:20)?\d\d)?", x.replace("set ", "sep ")
        )
        if not match or not (month := _MONTHS.get(match[1])):
            continue
        years = [
            s for p, q, s in heads if (a, b) == (p, q) and re.fullmatch(r"20\d\d", s)
        ]
        if match[2]:
            years.append(match[2])
        if len(years) != 1:
            return
        year = 2000 + int(years[0][-2:])
        offset = 12 * (end.year - year) + end.month - month
        if offset not in (0, 3, 6, 9, 12) or offset in offsets:
            return
        offsets[offset] = i
    if 0 not in offsets or len(offsets) < 2:
        return
    for offset in offsets.keys() & {0, 12}:
        i = offsets[offset]
        year = end.year - offset // 12
        day = monthrange(year, end.month)[1]
        heads[i] = (*heads[i][:2], f"{day} {month_abbr[end.month].lower()} {year}")


def _period_heads(labels):
    if len(labels) >= 2 and len(set(labels)) == len(labels):
        return [(i, i + 1, label) for i, label in enumerate(labels, 1)]


def _positioned_rows(title):
    dates = []
    spans = []
    left = label = None
    values = []
    for cell in title.itersiblings("div"):
        pos = re.search(
            r"left:(\d+(?:\.\d+)?)px;top:(\d+(?:\.\d+)?)px", cell.get("style", "")
        )
        if not pos:
            continue
        x, y = float(pos[1]), pos[2]
        text = " ".join("".join(cell.itertext()).lower().split())
        if not text:
            continue
        if left is None:
            if _MONEY.match(text) and _SCALE.search(text):
                left, level, units = x, y, text
            elif text in ("for the quarter ended", "year-to-date"):
                spans.append(text)
            else:
                return
        elif y == level:
            if re.fullmatch(r"\d\d?\.\d\d?\.\d\d", text):
                dates.append((x, text))
            elif text != "note":
                return
        elif x == left:
            if label is None:
                days = [day for _, day in dates]
                spans = spans or [""]
                if not days or days.count(days[0]) != len(spans):
                    return
                labels = []
                for day in days:
                    if day == days[0]:
                        span = spans.pop(0)
                    labels.append(f"{span} {day}".strip())
                periods = _period_heads(labels)
                if not periods:
                    return
                gap = min(b[0] - a[0] for a, b in pairwise(dates)) / 2
                if gap <= 0:
                    return
                yield [(0, 1, units), *periods]
            elif label and len(values) == len(dates):
                yield [(0, 1, label), *values]
            if text == "liabilities":
                yield [(0, 1, text)]
            label = text
            values = []
        elif label and x >= dates[0][0] - gap:
            if not values:
                line = y
            if y == line:
                k = len(values)
                if (
                    k >= len(dates)
                    or abs(dates[k][0] - x) >= gap
                    or not (text in DASHES or _NUMBER.fullmatch(text))
                ):
                    label = ""
                else:
                    values.append((k + 1, k + 2, text))
    if label and len(values) == len(dates):
        yield [(0, 1, label), *values]


def _has_amount(row):
    return any(
        _NUMBER.fullmatch(x) and not re.fullmatch("20[0-9][0-9]", x) for _, _, x in row
    )


def _headers(rows):
    heads = []
    for row in rows:
        if any(re.search("[a-z]", x) for _, _, x in row) and _has_amount(row):
            break
        heads.extend(row)
        if len(heads) > 50:
            return
    else:
        return
    heading = " ".join(x for _, _, x in heads)
    return heads, heading, row


def _continues_flow(table, heads, row, source, columns, totals):
    anchor = totals.get(row[0][2])
    if not anchor or row[0][:2] != anchor[0][:2] or row[1:] != anchor[1:]:
        return False
    if heads and not heads[0][0]:
        caption = heads[0][2]
        if (
            _SCALE.search(caption)
            or currency_codes(caption)
            or _TITLES.search(caption)
            or _NON_GROUP.search(caption)
            or re.search(
                r"\d|\b(?:months?|weeks?|years?|quarters?|divisions?|subsidiar(?:y|ies)|parent|per share)\b",
                caption,
            )
        ):
            return False
        heads = heads[1:]
    if heads and heads != columns[-len(heads) :]:
        return False
    for sibling in table.itersiblings(preceding=True):
        if (sibling.tail or "").strip():
            return False
        if sibling is source:
            return True
        if sibling.tag not in {"p", "br", "div", "span"} or any(
            s.strip() for s in sibling.itertext()
        ):
            return False
    return False


def _table(table, title, previous):
    if table is None:
        return _statement_page(title)
    rows = _rows(table) if table.tag == "table" else _positioned_rows(table)
    section = _headers(rows)
    if not section:
        return
    heads, heading, row = section
    if previous:
        source, header, totals = previous
        if totals:
            if _continues_flow(table, heads, row, source, header[1], totals):
                layout = [c[:2] for c in row]
                body = takewhile(
                    lambda r: [c[:2] for c in r] == layout and _has_amount(r), rows
                )
                return *header, row, body, True
            previous = None
    continuation = (
        previous
        and not _TITLES.search(title)
        and (
            "equity and liabilities" in heading
            or "liabilities and equity" in heading
            or _LIABILITY_GROUP.fullmatch(heading.rstrip(":"))
            or title.endswith("current liabilities")
            or not heads
            and row[0][2].startswith("liabilities ")
            or "total assets" in title
            and ("liabilities" in heading or title.endswith("liabilities and equity"))
            or "total liabilities" in title
            and re.search(r"\b(?:equity|net assets):?$", heading)
        )
    )
    if continuation:
        if not heads and (
            section := re.search(r"\b(?:non[- ]?)?current liabilities$", title)
        ):
            heads.append((0, 1, section[0]))
        title, prior, _ = header
        if not re.search(r"\d", heading):
            heads = prior + heads
            heading = " ".join(x for _, _, x in heads)
    return title, heads, heading, row, rows, continuation


_SPAN = re.compile(
    r"(?:three|six|nine|[369]) months(?: ended)?|[123] ?(?:st|nd|rd) quarter"
)
_PAGE_HEADER = re.compile(
    rf"((?:(?:{_SPAN.pattern}) )*)"
    r"((?:[a-z]{3,9} \d{1,2}, (?:20\d\d )?)*)"
    r"(\((?:unaudited, )?(?:in )?(?:million|thousand|m\$)[^)]*\)(?:\([a-z]\))?)"
    r"((?: (?:1 ?st half )?20\d\d)*)"
    rf"|({_MONEY.pattern} (?:(?:{_SPAN.pattern}) )?(?:figures in )?(?:millions|thousands)"
    r"(?: unless otherwise stated)?(?: notes?)?)(?: for the)?"
    r"((?: (?:three|six|nine)-month period ended [a-z]+ \d\d)*)"
    r"((?: (?:on )?(?:[a-z]{3,9} (?:\d\d?, )?)?20\d\d){2,})"
    rf"|((?:{_SPAN.pattern}) \d\d? [a-z]{{3,9}}) (?:\(unaudited\) )?"
    r"(20\d\d 20\d\d) (?P<unit>[£€$]m) (?P=unit)\b"
)


def _statement_page(text):
    if "consolidated basis. " in text[:110]:
        text = "consolidated " + text.partition("consolidated basis. ")[2]
    if "condensed consolidated " in text[:110]:
        text = "consolidated " + text.partition("condensed consolidated ")[2]
    top = text.startswith("consolidated ")
    title = (
        text.removeprefix("consolidated ")
        if top
        else text.rpartition("consolidated ")[2]
    )
    match = _TITLES.match(title) if top else _TITLES.fullmatch(title)
    if not match or "comprehensive" in match[0]:
        return
    headers = (h for h in _PAGE_HEADER.finditer(text) if h[2] or h[4] or h[7] or h[8])
    head = next(headers, None)
    if not head or any(h[0] != head[0] for h in headers):
        return
    scale = head[3] or head[5] or head["unit"]
    if head[8]:
        dates = head[9].split()
        days, spans = dates, [head[8]]
    elif head[7]:
        dates = re.findall(r"(?:[a-z]{3,9} (?:\d\d?, )?)?20\d\d", head[7])
        days = [x for x in dates if len(x) > 4]
        spans = _SPAN.findall(scale) or re.findall(
            r"[a-z]+ months ended [a-z]+ \d\d",
            head[6].replace("-month period", " months"),
        )
    else:
        days = re.findall(r"[a-z]+ \d{1,2},(?: 20\d\d)?", head[2])
        years = re.findall(r"20\d\d", head[4]) or [""] * len(days)
        if days and len(days) != len(years):
            return
        dates = [f"{d} {y}".strip() for d, y in zip(days or [""] * len(years), years)]
        spans = _SPAN.findall(head[1])
    if match.lastgroup == "balance":
        if not days:
            return
        spans = [""]
    elif "half" in (head[4] or ""):
        if head[4].count("half") != len(dates) or spans:
            return
        spans = ["half year"]
    n = len(dates)
    if days and len(days) != n or not spans or n % len(spans):
        return
    size = n // len(spans)
    if size > 1 and dates != dates[:size] * len(spans):
        return
    heads = _period_heads(
        [f"{spans[i // size]} {day}".strip() for i, day in enumerate(dates)]
    )
    if not heads:
        return
    if top:
        text = (
            title[match.end() :].strip().removeprefix("continuing operations ")
            if head[5]
            else text[head.end() :]
        )
    body = text.replace(head[0], " ")
    if match.lastgroup == "balance":
        body = re.sub(
            r"^(?:\(unaudited\) )*assets (?:(?:non[- ]?)?current assets )?",
            "",
            body.lstrip(),
        )
    body = re.split(r"\bnon[- ](?:ifrs|gaap) measures\b", body, maxsplit=1)[0]
    rows = []
    label = ""
    for numeric, tokens in groupby(
        body.split(), lambda s: s in DASHES or bool(_NUMBER.fullmatch(s))
    ):
        if not numeric:
            label = " ".join(tokens).rstrip("0123456789")
            continue
        amounts = list(tokens)
        if "note" in scale and re.fullmatch(r"\d\d?", amounts[0]):
            amounts.pop(0)
        if len(amounts) != n or not label:
            continue
        if ": " in label:
            heading, label = label.rsplit(": ", 1)
            rows.append([(0, 1, heading)])
        if section := re.match(
            r"cash flows? (?:used in|from) (?:operating|investing|financing) activities ",
            label,
        ):
            rows.append([(0, 1, section[0].strip())])
            label = label[section.end() :]
        rows.append([(0, 1, label), *((i, i + 1, x) for i, x in enumerate(amounts, 1))])
    if len(rows) >= 2:
        body = iter(rows)
        return "consolidated " + match[0], heads, scale, next(body), body, False


def _equity_counts(heads, rows, text, scale, start, end):
    columns = []
    for a, b, heading in heads:
        if re.match(r"(?:number of )?(?:common|ordinary) shares ", heading) and (
            "#" in heading or "number of" in heading
        ):
            power = share_scale(heading.replace("# ", ""), "")
            if power is not None:
                columns.append(("common_shares", a, b, power))
        elif heading in {"units", "amount"} and "except unit" in text:
            groups = {s for p, q, s in heads if p <= a < q}
            if heading == "units" and "common unitholders" in groups:
                columns.append(("pooled_common_shares", a, b, 0))
            if heading == "amount" and "general partner" in groups:
                columns.append(("general_partner_equity", a, b, scale))
    if not columns:
        return
    for cells in rows:
        label = cells[0][2]
        if not label.startswith(("balance", "as at ", "as of ")):
            continue
        if not (dates := _column(label, start, end, True, None)):
            continue
        values = {}
        for name, left, right, power in columns:
            for col, _, raw in cells:
                if left <= col < right and (n := _NUMBER.fullmatch(raw)):
                    value = Decimal(n[1].translate(_NUMERIC)).scaleb(power)
                    values[name] = -value if "(" in raw else value
        if len(values) == len(columns) and values.keys() in (
            {"common_shares"},
            {"pooled_common_shares", "general_partner_equity"},
        ):
            for name, value in values.items():
                yield dates, name, value, 0


_SUPPLEMENT = 3
_STATEMENT_FIELDS = {
    "balance": _BALANCE,
    "cash": _CASH,
    "reconciliation": _CASH,
    "charges": _DA_ROW,
}


def _statement(
    table, start, end, year, currency, balance_priority, order, declared, totals
):
    title, heads, heading, row, rows, continuation = table
    full_title = title + " " + heading
    matches = list(_TITLES.finditer(full_title))
    issuer = title[-180:].rpartition(" reconciliations of non-gaap")[0]
    has_total = any(x == "total" for _, _, x in heads)
    summary = "reported results" in heading or (
        re.fullmatch(
            r"(?:(?:net|operating|total) )?(?:revenues?|sales)[¹²]?", row[0][2]
        )
        and (
            heading.startswith(("financial overview ", "financial highlights "))
            or title.endswith(("highlight summary", "financial summary"))
            or "financial summary amounts " in title[-100:]
            or "operating income and operating expenses" in title[-100:]
            or re.search(
                r"\b(?:financial(?: and (?:operating|operational))?|(?:operating|operational) and financial) (?:highlights|overview)$",
                title,
            )
        )
    )
    if not matches and row[0][2].endswith(" units)"):
        group = False
        while row and row[0][2].endswith(" units)"):
            group |= row[0][2].startswith("consolidated ")
            row = next(rows, None)
        if (
            not group
            or not row
            or not (total := re.fullmatch(rf"({NET_SALES}) \(([^()]+)\)", row[0][2]))
        ):
            return
        row[0] = (*row[0][:2], total[1])
        heading, rows, summary = total[2], iter(()), True
    if row[0][2] in {"as reported", "as reported and comparable"} and re.match(
        r"(?:adjusted )?(?:net )?(?:revenues?|sales)\b(?! (?:per|from|by)\b)", heading
    ):
        row[0] = (*row[0][:2], "revenue")
        summary = True
    lead, text, priority = title, heading, 2
    if has_total and "total segment" in heading and SALES_LINE.fullmatch(row[0][2]):
        for row in rows:
            if re.fullmatch(r"total revenues? from external customers", row[0][2]):
                break
        else:
            return
        row[0] = (*row[0][:2], "total revenue")
        kind, priority, lead = "income", 0, title.removesuffix(" by segment")
        rows = ()
    elif (
        not matches
        and "equipment" in title[-160:]
        and re.search(
            r" (?:impairment|depreciation|amorti[sz]ation) charges?$", row[0][2]
        )
    ):
        kind, priority = "charges", _SUPPLEMENT
    elif (
        not matches
        and heading.endswith(row[0][2] + " reconciliation")
        and _INCOME(row[0][2])
    ):
        kind, priority = "income", _SUPPLEMENT
    elif (
        (
            not matches
            or "reconciliation of basic" in title[-140:]
            or "basic diluted" in heading
        )
        and "ebitda" not in title[-150:]
        and (
            "basic eps" in heading
            or "earnings per ads" in heading
            or "basic" in row[0][2]
            and "shares" in row[0][2]
            or "weighted average number of" in title
            or re.search(
                r"basic and diluted (?:common |ordinary )?shares outstanding|"
                r"\b(?:earnings|income|loss|profit)\)? per (?:(?:common|ordinary) )?share\b|\beps\b",
                title[-140:],
            )
        )
    ):
        kind, text = "shares", full_title
    elif matches and not summary:
        match = matches[-1]
        kind = match.lastgroup
        lead = full_title[: match.start()]
        suffix = full_title[match.end() :]
        text = full_title[match.start() :]
        if kind == "cash" and re.search(
            r"\b(?:comparable to|can be found)\b", title[match.end() :]
        ):
            return
        if re.search(
            r"\bconsolidated (?:in|into) (?:the |our )?$", lead
        ) or suffix.startswith((".", ",", ";", " to ", " captions", " components")):
            return
        if "highlights" in lead[-55:] or suffix.startswith(" data"):
            priority = 2
        else:
            priority = 0 if re.search(r"\bconsolidated\b", lead[-55:]) else 1
        if suffix.startswith((" information", " analysis")):
            if kind != "balance":
                return
            priority = 2
    elif (
        issuer
        or re.search(
            r"\breconciliation of (?:gaap and non-gaap|(?:net |reported )?(?:income|loss|earnings|profit)(?: before tax)? to (?:adjusted )?ebitda)\b",
            title[-150:],
        )
        or (
            "ebitda" in title[-150:]
            and _INCOME(row[0][2]) in {"consolidated_net_income", "parent_net_income"}
        )
    ):
        kind, priority = "income", _SUPPLEMENT
    elif re.search(r"\bcash flows? from investing activities$", heading) or re.match(
        r"net cash .*\bcontinuing operating activities\b", row[0][2]
    ):
        kind, priority = "cash", 1
    elif "free cash flow" in title[-150:] and re.match(
        r"net cash .*\boperating activities\b|change in cash and cash equivalents",
        row[0][2],
    ):
        kind = "reconciliation"
    elif (
        row[0][2] == "total assets"
        and re.search(r"\bas (?:at|of)\b", heading)
        or re.fullmatch(r"cash(?: and (?:cash )?equivalents?)?", row[0][2])
        and re.search(r"financial (?:position|condition)(?: data| \d+\.)?$", title)
    ):
        kind = "balance"
    else:
        lead = title.rpartition("financial results")[0] or title
        if not (
            re.search(
                r"\b(?:(?:consolidated|group) (?:financial )?(?:summary|results)\b(?!.*\b(?:appendix|strategy update)\b)|(?:summary|quarterly) financial information)\b",
                title[-150:],
            )
            or summary
            or "quarterly results" in heading
            and title.endswith(" revenue")
            or (
                "quarterly results" in heading
                or "selected financial information" in title[-150:]
            )
            and row[0][2] in {"total revenue", "total revenues"}
            or has_total
            and "elimination" in heading
            or re.match(r"(?:q[1-3] |quarter ended |financial summary )", heading)
            and re.search(r"\b(?:q[1-3] fy|reported f)\d\d\b", heading)
            or "figures in" in heading
            and re.fullmatch(r"total (?:net )?(?:sales|revenues?)", row[0][2])
        ):
            if "ended" not in heading or "cash flow" not in row[0][2]:
                return
            for head in rows:
                if re.match(r"as (?:of|at)\b", head[0][2]):
                    break
                if len(head) == 1:
                    lead = head[0][2]
            else:
                return
            section = _headers(chain([head], rows))
            if not section:
                return
            heads, heading, row = section
            if row[0][2] != "total assets":
                return
            kind, text = "balance", heading
        else:
            kind = "income"
    classify = _STATEMENT_FIELDS.get(kind, _INCOME)
    scope = lead[-70:]
    if priority == 1 and len(lead) > len(title):
        context = title[: matches[0].start()]
        scope = context[-70:] + " " + scope
    if (
        kind == "balance"
        and priority == 2
        and re.search(
            r"\b(?:on a continuing basis|continuing operations only)\b", title
        )
    ):
        return
    if _NON_GROUP.search(scope) or re.search(
        r"summary of (?!consolidated\b|group\b)\w+ $", lead
    ):
        return
    if re.search(
        r"\b(?:parent[- ](?:company[- ])?only|separate(?:[- ]parent[- ]company)?)(?:[\s(),:-]+(?:condensed|interim|unaudited|financial))*[\s(),:-]*$",
        scope,
    ):
        return
    units = _SCALE.search(text)
    if not units and kind == "balance":
        units = _SCALE.search(row[0][2])
    if not units:
        text = lead[-110:] + text
        units = _SCALE.search(text)
    if kind == "shares" and not units:
        scale = 0
    elif units:
        scale = {"thousand": 3, "crore": 7, "billion": 9}.get(units.lastgroup, 6)
    elif re.search(
        r"expressed in (?:united states|u\.s\.|us|canadian) dollars?\b", text
    ):
        text = re.sub(r"\bdollar\b", "dollars", text)
        scale = 0
    else:
        return
    if re.search(
        r"\b(?:by segment|per segment|segment reporting|pro forma|parent[- ](?:company[- ])?only|by (?:product and )?currency|vs)\b",
        text,
    ):
        return
    annual = year.facts if year else {}
    anchored = revenue(annual) is not None
    reference = annual.get("common_shares") or annual.get("basic_shares")
    head_codes = {cell: currency_codes(cell) for _, _, cell in heads}
    money = currency_codes(text).union(*head_codes.values()) or (
        declared if len(declared) == 1 else ()
    )
    if not anchored and len(money) > 1:
        return
    if not money and scale == 7 and currency != "INR":
        return
    if (
        not money
        and re.search(r"\bpesos?\b", text)
        and currency not in {"MXN", "ARS", "CLP", "COP", "PHP", "UYU", "DOP", "CUP"}
    ):
        return
    if kind == "equity":
        if priority == 0 and (money == {currency} or not money and anchored):
            yield from _equity_counts(
                heads, chain([row], rows), text, scale, start, end
            )
        return
    _align(heads, row)
    shared_day = None
    duration = ""
    if (
        heads
        and heads[0][0] == 0
        and heads[0][2].endswith("three months ended")
        and len(_DAY.findall(heading)) >= 3
        and not re.search(r"(?:six|nine|twelve|6|9|12) months", heading)
    ):
        duration = "three months ended"
    if kind == "shares" and (
        length := re.search(r"first (?:three|six|nine) months", title)
    ):
        duration = length[0]
    before, _, after = title.rpartition("ended ")
    if start and (
        kind == "balance"
        and (priority < balance_priority or continuation)
        or (kind == "income" and "quarter" in heading and "up to" in heading)
    ):
        _month_end(heads, start, end)
    if kind == "balance" and not _DAY.search(heading):
        caption = title[matches[-1].end() :] if matches else title
        by_year = defaultdict(list)
        for day in re.finditer(
            rf"(?:(?:{_DAY.pattern}),? |\b\d{{1,2}}/\d{{1,2}}/)(20\d\d)\b",
            caption + " " + heading,
        ):
            by_year[day[5]].append(day[0])
        heads = [
            (a, b, by_year[x][0] if len(by_year.get(x, ())) == 1 else x)
            for a, b, x in heads
        ]
        if len(_DAY.findall(caption)) == 1:
            if end is None:
                after = caption[_DAY.search(caption).start() :]
            elif not by_year:
                after = re.sub(r"^.*\bas (?:at|of) ", "", caption)
    if match := _DAY.match(after):
        a, b, c, d = match.groups()
        shared_day = _MONTHS[a or d], int(b or c)
        if span := re.search(
            r"\b(?:for|between) (?:the )?(?:first )?((?:three|six|nine|twelve|3|6|9|12)[ -]months?(?: periods?)?|(?:two |three )?quarters?|periods?) $",
            before[matches[-1].end() :] if matches else before,
        ):
            duration = span[1] + " ended"
        elif end is None and before.endswith(("year ", "years ")):
            duration = "year ended"
    aligned = []
    for a, b, x in heads:
        if len(set(re.findall(r"\b20\d\d\b", x))) > 1:
            if "ended" not in x or len(_DAY.findall(x)) != 1:
                continue
            x = re.sub(r"\b20\d\d\b", "", x)
        aligned.append((a, b, x))
    heads = aligned
    columns = {}
    parts = defaultdict(dict)
    maturities = {}
    loans = set()
    note_column = next((a for a, _, x in heads if x in {"note", "notes"}), None)
    section = heads[-1][2].rstrip(":") if heads else ""
    previous = ""
    sales = False
    separate_income = False
    taxes = {}
    bank = kind == "income" and "net_interest_income" in annual
    gross_interest = False
    if kind == "income" and re.fullmatch(r"revenues?,? net of .+", section):
        section = "revenue"
    sales_before_costs = (
        kind == "income"
        and priority < 2
        and SALES_LINE.fullmatch(row[0][2])
        and not EXPENSE_LINE.search(row[0][2])
    )
    body = chain([row], rows)
    groups = []
    heading_first = False
    if kind == "balance" or kind == "cash" and "investing activities" in heading:
        body = list(body)
        for split, _, header in heads:
            if split and (
                "assets" in heading
                and header.startswith(
                    ("liabilities and equity", "equity and liabilities")
                )
                or "operating activities" in heading
                and header.endswith("investing activities")
            ):
                body = [
                    side
                    for right in (False, True)
                    for cells in body
                    if (side := [c for c in cells if (c[0] >= split) == right])
                ]
                break
    if kind == "balance":
        groups = _balance_groups(body, heading)
        first = groups[0] if groups else "liabilities"
        if section == "current" and heading.endswith("assets current"):
            section = "current assets"
        if (
            continuation or "liabilities" in heading
        ) and not _LIABILITY_GROUP.fullmatch(section):
            section = first
    panel = (
        next((x for a, _, x in heads if not a and re.fullmatch(r"20\d\d", x)), "")
        if kind == "income"
        else ""
    )
    total_column = "total" if has_total and kind == "income" and not panel else None
    if kind == "cash" and "excl." in heading:
        issuer = lead.rstrip().removesuffix(" consolidated").removesuffix(" condensed")
    if issuer:
        labels = defaultdict(list)
        for a, b, x in heads:
            labels[a, b].append(x)
        names = (" ".join(words) for words in labels.values())
        group = {name for name in names if issuer.endswith(" " + name)}
        if len(group) != 1:
            return
        total_column = group.pop()

    def column_dates(pos, left, right):
        labels = [x for a, b, x in heads if a <= pos < b]
        header = " ".join(labels)
        if total_column and total_column not in header:
            return
        if panel and header.startswith("total "):
            header += " " + panel
        if kind == "shares":
            if header == "common" and "preferred" in heading:
                header += " " + " ".join(
                    x for a, b, x in heads if a == pos + 1 and b - a > 1
                )
            if "diluted" in header or "preferred" in heading and "common" not in header:
                return
        else:
            codes = (
                currency_codes(header).union(*(head_codes.get(x, ()) for x in labels))
                or money
            )
            if codes != {currency} and (codes or not anchored):
                return
        axis = " ".join(x for a, b, x in heads if left < b and right > a and "end" in x)
        return _column(
            f"{header} {axis} {duration}",
            start,
            end,
            kind == "balance",
            shared_day,
        )

    operating = (
        kind == "cash"
        and section.endswith("operating activities")
        and not re.search(r"\b(?:continuing|discontinued)\b", section)
    )
    for cells, following in pairwise(chain(body, [()])):
        ends_operations = (
            operating
            and len(following) == 1
            and re.search(r"\b(?:investing|financing) activities:?$", following[0][2])
        )
        if ends_operations:
            operating = False
        if panel and not cells[0][0] and re.fullmatch(r"20\d\d(?: \d+)?", cells[0][2]):
            panel = cells[0][2][:4]
            columns.clear()
            continue
        label_cell = next(
            (
                cell
                for cell in cells
                if len(cell[2]) > 3 and re.search("[a-z]{2}", cell[2])
            ),
            None,
        )
        if not label_cell:
            if sales_before_costs and not sales and SALES_LINE.fullmatch(previous):
                section = "revenue"
            if (
                ends_operations
                or kind == "cash"
                and previous.endswith("discontinued operating activities")
            ):
                section = "net cash from operating activities"
            if (
                not cells[0][0]
                and not (kind == "balance" and _NUMBER.fullmatch(row[0][2]))
                or section in groups
                or section
                not in {
                    "current assets",
                    "current liabilities",
                    "revenues",
                    "revenue",
                    "cost of revenues",
                    "cost of revenue",
                    "net cash from operating activities",
                }
            ):
                continue
            label_cell = (0, 1, section)
            section = ""
        left, right, label = label_cell
        if kind == "income" and "gain" in label:
            label = re.sub(r"\( *loss *\) gain|gain \( *loss *\)", "income", label)
        label = (
            re.sub(
                r"\s*\( *(?:notes? )?(?:(?!000)\d[^)]*|[ivx]+)\)+|(?:/\s*)?\((?:loss|income|profit|used in)\)(?:\s*/)?|,",
                "",
                label,
            )
            .strip(" :*¹²³⁰⁴⁵⁶⁷⁸⁹⁾")
            .lstrip("-–—\x96\x97 ")
        )
        label = re.sub(
            r"\s+(?:\d+(?:,\d+)*\)?|\[\s*\d+\])$",
            "",
            " ".join(label.rstrip("-+").split()),
        )
        if label == "total" and re.fullmatch("total non[- ]?current assets", previous):
            label = "total assets"
        if kind == "cash":
            label = re.sub(r"^\((purchases?|acquisitions?)\) ", r"\1 ", label)
        if kind == "income":
            label = label.replace("and other comprehensive ", "and comprehensive ")
            if label.startswith("profits"):
                label = re.sub(r"^profits\b", "profit", label)
            if " the " in label:
                label = re.sub(r" (?:for|of) the (?:periods?|quarter|year)$", "", label)
                if label == "at the end" and "shares" in previous:
                    label = previous + " " + label
                if label in {"income", "profit", "loss"}:
                    label = "net " + label
        if label == "shareholders" and previous == "attributable to":
            label = "net profit attributable to shareholders"
        if label == "profit" and previous == "total taxes":
            label = "net profit"
        prior, previous = previous, label
        if taxes and label.startswith("deferred income tax"):
            taxes.clear()
        if kind == "shares" and "months ended" in label:
            break
        if cells[0] == label_cell and (
            len(cells) == 1 or len(cells) == 2 and cells[1][0] == note_column
        ):
            if (
                section in {"liabilities", "current assets"}
                or _LIABILITY_GROUP.fullmatch(section)
            ) and not re.fullmatch(
                r"(?:non[- ]?)?current(?: liabilities)?|.*(?:assets|liabilities|equity)",
                label,
            ):
                continue
            section = prior if label == "attributable to" else label
            if label == "current" and prior in {"assets", "liabilities"}:
                section = "current " + prior
            if priority == _SUPPLEMENT and ("eps" in label or "per share" in label):
                kind = "shares"
            if kind == "balance" and label in {
                "liabilities",
                "equity and liabilities",
                "liabilities and equity",
                "payables",
            }:
                section = first
            continue
        if kind == "balance":
            if label in {"total assets", "total equity"}:
                section = first
            elif group := _LIABILITY_GROUP.fullmatch(label):
                heading_first |= label == group[1] and prior in {
                    "total assets",
                    "total equity",
                }
                if heading_first:
                    section = group[1]
                elif group[1] == "current liabilities":
                    section = "non-current liabilities"
                elif section == "current liabilities" and label_cell[2].endswith(":"):
                    label, section = section, label
                else:
                    section = "current liabilities"
            elif (
                label.startswith("financial liabilities ")
                and "current" not in section
                and "liabilities" in section
            ):
                section = label
            elif label == "total liabilities":
                section = ""
        if kind == "cash" and re.match(
            r"non[- ]?cash (?:investing|financing)", section
        ):
            continue
        if (
            kind == "cash"
            and "financing" in section
            and label in {"dividends", "cash dividends"}
        ):
            label = "dividends paid"
        if (
            kind == "cash"
            and "investing" in section
            and re.fullmatch(
                r"(?:\w+ )?propert(?:y|ies) plant and equipment|equipment additions"
                r"|(?:\w+ )?equipment and improvements to (?:\w+ )?assets",
                label,
            )
        ):
            cells = [
                c for c in cells if c[2].startswith(("(", "-", "−")) or c[2] in DASHES
            ]
            label = "purchases of property plant and equipment"
        elif kind == "cash" and prior == "payments" and label == "tangible assets":
            label = "payments for tangible assets"
        elif label == "property plant and equipment":
            label = section + " " + label
        if kind == "charges":
            label = re.sub(
                r"(.+) (depreciation|amorti[sz]ation) charges?$", r"\2 of \1", label
            )
        elif priority == _SUPPLEMENT:
            if label.startswith(
                ("add: amortization of intangible assets", "add: depreciation")
            ):
                label = label.removeprefix("add: ")
                if label.endswith("acquisitions"):
                    label = label.partition(" resulting from ")[0]
            elif label == "non-gaap ebitda":
                label = "adjusted ebitda"
        if label.endswith(" expense") and "direct_cost:" + label + "s" in annual:
            label += "s"
        if label == "other amortization" and "intangible_amortization" in annual:
            label = "amortization"
        if label == "depreciation" and re.search(
            r"\bdepreciation \(?including amorti[sz]ation\b", title
        ):
            label = "depreciation and amortization"
        if kind == "income" and "cost" in label:
            label = cost_label(label)
        if (
            sales
            and not bank
            and priority < 2
            and (
                label == "gross margin"
                and "%" not in section
                and all("%" not in v for _, _, v in cells)
                or "gross_profit" in annual
                and ACTIVITY_RESULT.fullmatch(label)
            )
        ):
            label = "gross profit"
        if bank:
            if section == "other income" and label in {
                "total other income",
                "total non-financial income",
            }:
                label = "noninterest income"
            if re.fullmatch(r"interest income/ ?\(charges\)", label):
                label = "net interest income"
            if label.startswith(
                ("interest earned", "interest income", "total interest income")
            ):
                gross_interest = True
            elif label == "net interest income":
                gross_interest = False
            elif (label == "total income" and not gross_interest) or re.fullmatch(
                BEFORE_CREDIT_LOSSES, label
            ):
                label = "revenue"
            elif (
                sales
                and label == "net operating income"
                or (
                    not sales
                    and label == "operating income"
                    and "operating expenses" not in prior
                )
            ):
                continue
        if sales_before_costs and EXPENSE_LINE.search(label):
            sales_before_costs = False
        combined = sales_before_costs and label == "total operating income"
        field = classify("revenue" if combined else label) if kind != "shares" else None
        if (
            not field
            and sales_before_costs
            and following
            and (
                cells is row
                or label.endswith(" revenue")
                and row[0][2] == label.removesuffix(" revenue") + " sales"
            )
            and (
                EXPENSE_LINE.search(following[0][2])
                or following[0][2] == "other income"
            )
        ):
            field = "revenue"
            combined = True
        elif not field and priority == 2 and kind == "income":
            field = _CASH(
                "operating cash flow" if label == "cash flow from operations" else label
            )
        part = False
        rank = priority
        if field:
            name = field
            if kind == "reconciliation" and name != "free_cash_flow":
                continue
            if (
                name == "noncontrolling_income"
                and label.startswith("non")
                and (total_column == "total" or "ebitda" in prior)
                or total_column == "total"
                and name in CAPEX_LABELS
                and "cash" not in label
            ):
                continue
            if name == "income_tax" and separate_income and priority != _SUPPLEMENT:
                continue
            if name in {"ebit", "ebitda"}:
                rank = (
                    label.startswith(("adjusted ", "normalized ", "normalised ")),
                    priority,
                )
            elif name == "operating_cash_flow":
                if (
                    label in {"operating activities", "operating cash flow"}
                    and "working capital" not in prior
                ):
                    continue
                net = label.startswith(("net ", "total "))
                if "continuing" in label:
                    name = "continuing_operating_cash_flow"
                elif "discontinued" in label:
                    name = "discontinued_operating_cash_flow"
                elif not net and "discontinued" not in prior:
                    name = "captioned_operating_cash_flow"
                rank = priority, not net
            elif name == "finance_leases":
                if not _LIABILITY_GROUP.fullmatch(section):
                    continue
                name = (
                    "current_finance_leases"
                    if section.startswith("current")
                    else "noncurrent_finance_leases"
                )
            elif name == "operating_expenses" and (
                sales or not section.startswith("operating ")
            ):
                continue
            elif name in FINANCE_LABELS and "operating_interest_expense" in annual:
                name = "operating_interest_expense"
            elif name == "parent_equity":
                if heading.rstrip(":").endswith("net assets") or (
                    label.startswith(("shareholders", "stockholders"))
                    and any(r[0][2] == "other comprehensive income" for r in body)
                ):
                    continue
                if re.fullmatch(_NCI, prior):
                    name = "consolidated_equity"
            if name == "consolidated_equity":
                rank = priority, label == "equity"
            elif name == "period_end_cash" and "equivalents" not in label:
                name, rank = "cash", 2
            elif name == "revenue":
                sales = True
                rank = (
                    priority,
                    bool(combined) or label.endswith(WITH_OTHER_INCOME),
                    order,
                    not (
                        "excise" in prior
                        or "sales tax" in prior
                        or label.startswith("net ")
                        and prior.startswith("other ")
                        and SALES_LINE.fullmatch(prior)
                    ),
                    not label.startswith("total "),
                    priority == 2
                    and not bank
                    and label.startswith("total net revenue"),
                )
            elif name in {"cost_of_revenue", "parent_equity"}:
                rank = priority, not label.startswith("total ")
            elif (
                name
                in {
                    "gross_profit",
                    "operating_income",
                    "pretax_income",
                    "consolidated_net_income",
                }
                and not bank
            ):
                sales = False
            elif name == "productive_asset_purchases":
                explicit = "cash capital expenditure" in label
                rank = priority, not (explicit and "investing" in section)
            elif name == "asset_purchase":
                if EXCLUDED_SPENDING.search(label):
                    continue
                name = "capex:" + label.replace(" ", "")
            elif name == "direct_cost":
                if not sales and not (priority < 2 and SALES_LINE.fullmatch(prior)):
                    continue
                name = "direct_cost:" + label.removeprefix("total ")
            elif name in DA_LABELS:
                rank = _da_quality(label), kind != "cash", priority
                if name == "cash_flow_da" and kind != "cash":
                    name = (
                        "da_excluding_intangible_amortization"
                        if priority == _SUPPLEMENT and "other amortization" in label
                        else "income_da"
                    )
            if name in {
                "parent_net_income",
                "common_income",
                "noncontrolling_income",
            } and ("comprehensive" in section or "comprehensive" in prior):
                continue
            if name in {"parent_net_income", "common_income"} and prior.endswith(
                ("continuing operations", "discontinued operations")
            ):
                continue
            if name == "consolidated_net_income":
                if "and comprehensive" in label and (
                    separate_income or priority == 2 or "summary of " in lead[-100:]
                ):
                    continue
                if re.match(
                    r"(?:basic |diluted )?(?:earnings|loss|profit) per (?:ordinary |common )?share",
                    section,
                ):
                    continue
                if prior.endswith("minority interest"):
                    name = "parent_net_income"
            if name in {
                "parent_net_income",
                "consolidated_net_income",
                "continuing_income",
            }:
                separate_income = True
        elif kind == "income" and sales and "direct_cost:" + label in annual:
            name = "direct_cost:" + label
        elif (
            kind == "cash"
            and "investing" in section
            and CAPITAL_IMPROVEMENTS.fullmatch(label)
        ):
            name = "capital_improvements"
        elif kind == "cash" and (
            "investing" in section
            and PROJECT_SPENDING.fullmatch(label)
            or "expenditures" in section
            and (
                label.endswith(" project")
                or "capex:" + label.replace(" ", "") in annual
            )
        ):
            name = "capex:" + label.replace(" ", "")
        elif (
            kind in {"balance", "income"}
            and "shares" in label
            and "average" not in section
            and _CLOSING_SHARES.fullmatch(label)
        ):
            name = "common_shares"
        elif kind in ("income", "shares"):
            if label == "basic" and ("average" in prior or "shares" in prior):
                label = prior + " " + label
            elif label.startswith("basic") and "average" in section:
                label = section + " " + label
            if (
                "shares" not in label
                and "common stock outstanding" not in label
                or not re.search(
                    r"weighted[ -](?:average|avg\.)|average number of|shares used in (?:computation|calculation)",
                    label,
                )
                and not (label == "basic shares" and "basic and diluted" in title)
                or "post dilut" in label
                or "diluted" in label
                and "basic" not in label
                and "weighted and diluted" not in label
            ):
                continue
            name = "basic_shares"
        elif kind == "balance":
            label = re.sub(
                r" net of (?:unamortized |debt )?(?:discount|issuance|debt issuance|financing) costs?.*",
                "",
                label,
            )
            loan = LOAN_ROW.fullmatch(label)
            maturity = (loan[3] or loan[1] or section) if loan else ""
            part = not loan or not BORROWING_TOTAL.fullmatch(loan[2])
            if section == "current liabilities" and maturity.startswith("long"):
                name = "current_maturities"
            elif re.fullmatch(r"current(?: liabilities)?|short.term", maturity):
                part = part or "portion" in label or "maturities" in label
                name = "current_maturities" if part else "debt_current"
            elif re.fullmatch(
                r"(?:non-? ?current|long.term)(?: liabilities)?", maturity
            ):
                part = part or maturity.startswith("long") and "liabilities" in section
                name = "debt_noncurrent"
            elif maturity == "liabilities":
                name = "additional_borrowings" if part else "total_borrowings"
            elif maturity.startswith("financial liabilities"):
                name = "other_borrowings"
                part = True
            elif "liabilities" in section and (borrowing := borrowing_field(label)):
                name = borrowing
                if name == "borrowings_with_leases":
                    current = (
                        section.startswith("current") if "current" in section else None
                    )
                    name = combined_debt(label, current)
                    part = False
            else:
                continue
        else:
            continue
        shares = name in {"common_shares", "basic_shares"}
        if shares:
            exponent = share_scale(label, text)
            if exponent is None and re.search(
                r"except (?:for )?(?:.{0,22} and )?(?:number of |ordinary |common |ads/ordinary )?shares?\b",
                text,
            ):
                exponent = 0
        else:
            exponent = 0 if name.endswith(("_eps", "_per_share")) else scale
        magnitude = not field or field in _MAGNITUDES
        loss = re.match(r"(?:(?:net|operating|gross) )?loss(?: |$)", label)
        reverse = loss and re.search(r"\((?:income|profit|earnings)\)", label_cell[2])
        if name in {"due_liabilities", "debt_noncurrent"}:
            notes = label_cell[2].partition("note")[2]
            if not notes and re.search(r"\d\(\d+\)", cells[1][2]):
                notes = cells[1][2]
            refs = re.findall(r"\d+(?:\(\d+\))?", notes)
            if name == "debt_noncurrent":
                loans.update(refs)
        instant = name in {
            "period_end_cash",
            "cash",
            "cash_including_restricted",
            "common_shares",
        }
        anchor = (
            name in _FLOWS and priority == 0 and not continuation and len(cells) >= 3
        )
        dash_allowed = (
            kind == "cash" or kind == "balance" and (not field or name in _DEBT)
        )
        for pos, _, raw in cells:
            millions = shares and raw.endswith("m")
            number = _NUMBER.fullmatch(raw[:-1] if millions else raw)
            if not number and not (
                raw in DASHES
                and dash_allowed
                and any(
                    re.search(
                        r"\b20\d\d\b",
                        comparison := " ".join(
                            h for a, b, h in heads if x < b and y > a
                        ),
                    )
                    and not _OTHER_COLUMN.search(comparison)
                    for x, y, other in cells
                    if _NUMBER.fullmatch(other)
                )
            ):
                continue
            if pos not in columns:
                columns[pos] = column_dates(pos, left, right)
            if not (dates := columns[pos]):
                continue
            if instant:
                dates = None, dates[1]
            if not number:
                yield dates, name, Decimal(0), None
                continue
            value = Decimal(number[1].translate(_NUMERIC))
            if name == "interest_income_expense_net" or (loss and not reverse):
                value = -abs(value)
            elif magnitude:
                value = abs(value)
            elif ("(" in raw) != bool(reverse):
                value = -value
            power = 6 if millions else exponent
            if power is None:
                if (
                    name != "basic_shares"
                    or not reference
                    or not year.start <= dates[1].isoformat() <= year.end
                ):
                    continue
                counts = [
                    count
                    for candidate in {0, 3, 6, scale}
                    if reference / 10
                    <= (count := value.scaleb(candidate))
                    <= reference * 10
                ]
                if len(counts) != 1:
                    continue
                value = counts[0]
            elif power:
                value = value.scaleb(power)
            if name == "due_liabilities":
                maturities[dates] = (refs, value)
            elif name == "income_tax":
                taxes.setdefault(dates, value)
            elif name in DEPRECIATION_PARTS:
                parts[dates, "depreciation", rank].setdefault(name, value)
            elif part:
                parts[dates, name, rank].setdefault((section, label), value)
            else:
                if anchor and value:
                    totals[label] = cells
                yield dates, name, value, rank
    for dates, value in taxes.items():
        yield dates, "income_tax", value, priority
    for dates, (refs, amount) in maturities.items():
        if refs and loans.issuperset(refs):
            yield dates, "current_maturities", amount, priority
    for (dates, name, rank), amounts in parts.items():
        if name != "depreciation" or "equipment_depreciation" in amounts:
            yield dates, name, sum(amounts.values()), rank


_INCOME_FLOWS = {"consolidated_net_income", "parent_net_income", "operating_income"}
_FLOWS = _INCOME_FLOWS | CASH_PARTS | {"revenue", "operating_cash_flow"}


def needs_cover(document):
    return b"inlineXBRL" in document and (
        b":context " not in document
        or b":DocumentPeriodEndDate" not in document
        and b":DocumentFiscalPeriodFocus" not in document
    )


def complete_interim(summary, statement):
    if (
        "total_assets" not in statement.filing.facts
        or statement.filing.end != summary.filing.end
    ):
        return summary
    if statement.filing.start > summary.filing.start:
        return summary._replace(quarter=statement.filing)
    quarter = summary.quarter
    if summary.filing.start > statement.filing.start:
        quarter = summary.filing
    dates = {p[1:3] for p in statement.comparatives}
    missing = tuple(p for p in summary.comparatives if p[1:3] not in dates)
    return statement._replace(
        quarter=statement.quarter or quarter,
        comparatives=statement.comparatives + missing,
    )


def _tables(document):
    recent = deque(maxlen=8)
    declared = frozenset()
    root = etree.HTML(document)
    if root is None:
        return
    for node in root.iter():
        tag = node.tag
        if tag == "table":
            yield node, " ".join(recent)[-420:], declared
            continue
        content = node.text if isinstance(tag, str) else None
        for part in (content, node.tail):
            if not part or part.isspace():
                continue
            words = " ".join(part.lower().split())
            if (
                recent
                and tag in {"font", "span"}
                and part is content
                and part[0].isalpha()
            ):
                left = node.getprevious()
                prefix = (
                    node.getparent().text if left is None else left.tail or left.text
                )
                if prefix and prefix[-1].isalpha():
                    words = recent.pop() + words
            recent.append(words)
            if "all amounts" in words and (
                statement := re.search(
                    r"\ball amounts (?:are )?(?:(?:reported|expressed|stated|presented) )?in [^,;:()]{1,40}",
                    words,
                )
            ):
                declared = declared.union(currency_codes(statement[0]))
            if "(" not in words:
                if (
                    tag == "div"
                    and part is content
                    and "position:absolute" in node.get("style", "")
                    and "comprehensive" not in words
                    and _TITLES.fullmatch(words)
                ):
                    scope = " ".join(recent)
                    if "consolidated financial " in scope and "notes to" not in scope:
                        yield node, "consolidated " + words, declared
                continue
            if "consolidated " in words:
                for page in words.split(" | "):
                    if "consolidated " in page:
                        yield None, page, declared
            elif words.startswith("statement") and any(
                "consolidated basis. " in p[:110] for p in recent
            ):
                yield None, "consolidated " + words, declared


def _table_periods(tables, cik, currency, year, start, end, *, domestic=False):
    best = defaultdict(dict)
    balance_priority = 3
    page = None
    for order, (node, title, declared) in enumerate(tables):
        table = _table(node, title, page)
        if not table:
            continue
        if (
            domestic
            and not declared
            and any(value.startswith("$") for _, _, value in table[3][1:])
        ):
            declared = {"USD"}
        page = None
        totals = {}
        changes = {}
        for dates, name, value, priority in _statement(
            table, start, end, year, currency, balance_priority, order, declared, totals
        ):
            if name in {"total_assets", "total_liabilities"} and dates[1] == end:
                page = node, table[:3], totals
                if name == "total_assets":
                    balance_priority = min(priority, balance_priority)
            field = "income_da" if name == "cash_flow_da" else name
            key = dates, field
            previous = best[dates].get(field) if dates in best else None
            if (
                previous
                and (
                    name == "revenue"
                    and priority[:2] == previous[0][:2] == (0, False)
                    or name in {"pretax_income", "consolidated_net_income"}
                    and previous[0] == 0
                    and priority < 2
                )
                and not reconciles(previous[2], value)
            ):
                break
            if preferred(priority, changes.get(key, previous)):
                changes[key] = priority, name, value
        else:
            for (dates, field), candidate in changes.items():
                best[dates][field] = candidate
            if totals and node is not None:
                page = node, table[:3], totals
    periods, covers = {}, {}
    for dates, candidates in best.items():
        ctx = _Context(cik, *dates)
        facts = {name: value for _, name, value in candidates.values()}
        periods[ctx] = facts
        if not ctx.start:
            continue
        select_operating_cash_flow(facts)
        if (ctx.end not in covers or ctx.start < covers[ctx.end].start) and any(
            name not in _INCOME_FLOWS or candidates[name][0] != _SUPPLEMENT
            for name in facts.keys() & _FLOWS
        ):
            covers[ctx.end] = ctx
        net = facts.get("continuing_income", facts.get("consolidated_net_income"))
        if (
            net is not None
            and "income_tax" in facts
            and "pretax_income" in facts
            and reconciles(facts["income_tax"], net, -facts["pretax_income"])
        ):
            facts["income_tax"] = -facts["income_tax"]
    return periods, covers


def _offering_tables(document, issuer):
    owner = re.findall(r"\w+", issuer.lower())
    for node, title, declared in _tables(document):
        if node is None:
            continue
        prefix, _, statement = title.rpartition(" consolidated ")
        if not _TITLES.match(statement) or re.search(
            r"\b(?:pro forma|adjusted|percentage|summary)\b| data:?$", statement
        ):
            continue
        caption = re.split(r"table of contents|\bf-\d+\b", prefix)[-1].strip()
        quarterly = (
            prefix.endswith(" quarterly")
            and "our consolidated financial statements" in prefix
            and not re.search(r"\b(?:pro forma|adjusted|acquired)\b", prefix[-140:])
        )
        if (
            not quarterly
            and re.findall(r"\w+", caption.removesuffix(" and subsidiaries")) != owner
        ):
            continue
        yield node, "consolidated " + statement.replace(", continued ", " "), declared


def read_offering(document, cik, issuer, currency, filed, periodic, domestic):
    tables = _offering_tables(document, issuer)
    periods, covers = _table_periods(
        tables, cik, currency, None, None, None, domestic=domestic
    )
    periods = {
        c: p for c, p in periods.items() if c.end not in periodic and c.end <= filed
    }
    return {
        day: _report(covers[day], periods, currency)
        for day in sorted(covers)
        if covers[day] in periods
    }


def read_interim(document, cik, currency, end, cover=None, *, start=None, year=None):
    def matches(day):
        lag = (end - day).days
        return abs(lag) <= 7 if start else 0 <= lag <= DISCOVERY_DAYS

    if cover is not None or b"inlineXBRL" in document and b":context " in document:
        try:
            report = read_report(
                cover or document, document if cover else None, currency=currency
            )
        except _MissingFilingPeriod:
            return
        filing = report.filing
        actual = date.fromisoformat(filing.end)
        if filing.cik != cik or not matches(actual) or not filing.facts.keys() & _FLOWS:
            return
        first = date.fromisoformat(filing.start)
        if (
            quarter_span(first, actual)
            or first == start
            or (
                start is None
                and first in (quarter_start(actual, 2), quarter_start(actual, 3))
            )
        ):
            return report
        return
    periods, covers = _table_periods(_tables(document), cik, currency, year, start, end)
    cover = min(
        covers.values(), key=lambda c: (abs((c.end - end).days), c.start), default=None
    )
    if cover and matches(cover.end):
        return _report(cover, periods, currency, end_dated=start is not None)
