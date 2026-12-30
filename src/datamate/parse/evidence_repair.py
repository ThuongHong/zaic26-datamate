"""Round 5 AST proposals grounded in questions, schema and reviewed rulebook rows.

No references, evaluation metadata or identifiers are inputs. Proposals are
transactional: the caller validates and executes them before changing a candidate.
"""
import copy
import datetime as dt
import re
from functools import lru_cache

import pandas as pd

from datamate.exec.run import _model_line
from datamate.guard import COMPATIBLE, SEP, TRAIN, parse_rulebook
from datamate.parse.selection_evidence import catalog, folded, size_key

FAMILIES = {'catalog', 'composition', 'price_event'}


@lru_cache(maxsize=8)
def rulecards(text):
    """Only previously reviewed exact row hashes may authorize semantics."""
    cards = {}
    for section, content in parse_rulebook(text).items():
        for label, row in content.get('rows', {}).items():
            key = section + SEP + label
            accepted = {TRAIN.get(key)} | {x['hash'] for x in COMPATIBLE
                                          if x['section'] == section and x['row'] == label}
            if row['hash'] in accepted:
                cards[folded(label)] = {'ref': key, 'sha12': row['hash']}
    return cards


def contains(text, value):
    return bool(re.search(r'(?<!\w)' + re.escape(folded(value)) + r'(?!\w)', text))


def named_values(text, values):
    """Discard nested name spans, but preserve separately mentioned operands."""
    spans = [(m.start(), m.end(), value) for value in values
             for m in re.finditer(r'(?<!\w)' + re.escape(folded(value)) + r'(?!\w)', text)]
    return {value for start, end, value in spans
            if not any(a <= start and end <= b and (a, b) != (start, end) for a, b, _ in spans)}


def phone_groups(items):
    if items is None or 'item_group' not in items:
        return None
    values = {folded(x): x for x in items['item_group'].dropna().unique()}
    devices = sorted(k for k in values if k.startswith('may '))  # the catalogue's device groups (new / used phones)
    return [values[k] for k in devices] if len(devices) >= 2 else None


def price_events(canon):
    """Join recorded item keys and derive the immediately preceding recorded price."""
    history = canon.get('tables', {}).get('price_history')
    if not hasattr(history, 'columns') or not {'new_price', 'price_from'} <= set(history.columns):
        return None
    history = history.copy(deep=True)
    if 'item_name' not in history:
        items = catalog(canon)
        if items is None or not {'item_id', 'item_name'} <= set(items.columns) or 'item_id' not in history:
            return None
        keys = items[['item_id', 'item_name']].dropna().drop_duplicates()
        if keys['item_id'].duplicated().any():
            return None
        history = history.merge(keys, on='item_id', how='left', validate='many_to_one')
    identity = 'item_id' if 'item_id' in history else 'item_name'
    history['price_from'] = pd.to_datetime(history['price_from'], errors='coerce')
    history['new_price'] = pd.to_numeric(history['new_price'], errors='coerce')
    history = history.dropna(subset=[identity, 'item_name', 'price_from', 'new_price'])
    # Multiple prices on the same effective day have no justified ordering.
    conflicts = history.groupby([identity, 'price_from'])['new_price'].nunique()
    ambiguous = set(conflicts[conflicts > 1].index.get_level_values(0))
    history = history[~history[identity].isin(ambiguous)].drop_duplicates([identity, 'price_from'])
    history = history.sort_values([identity, 'price_from'])
    previous = history.groupby(identity)['new_price'].shift()
    if 'old_price' in history:
        recorded = pd.to_numeric(history['old_price'], errors='coerce')
        mismatch = recorded.notna() & previous.notna() & (recorded != previous)
        history['old_price'] = recorded.fillna(previous).mask(mismatch)
    else:
        history['old_price'] = previous
    return history


def _propose(spec, question, canon, as_of, enabled):
    q = folded(question)
    out = copy.deepcopy(spec)
    events = []
    cards = rulecards(canon.get('_rulebook_text', ''))
    items = catalog(canon)
    groups = phone_groups(items)

    def record(rule, family, before, precondition, provenance):
        if before != out:
            events.append({'rule': rule, 'family': family, 'path': '$',
                           'before': copy.deepcopy(before), 'after': copy.deepcopy(out),
                           'precondition': precondition, 'provenance': provenance})

    # A named catalogue item and new price uniquely identify the increase event.
    # This also constructs a missing/refused AST; no LLM reason string is used.
    if ('price_event' in enabled and 'hieu ung tang gia' in cards
            and re.search(r'%|\bphan tram\b', q)
            and re.search(r'\b(?:len|tang gia)\b', q)
            and re.search(r'\b(?:ke tu|ngay dau)\b', q)
            and not re.search(r'\b(?:khong|chua)\s+(?:tang|len)|\bkhong tinh ngay\b', q)
            and re.search(r'\b(?:lien truoc|ngay truoc|truoc do)\b', q)):
        history = price_events(canon)
        ns = {int(x) for x in re.findall(r'\b(\d+)\s+ngay\b', q)}
        money = re.findall(r'\blen\s+(?:gia\s+)?([\d.]+)\s*(?:d\b|dong\b)', q)
        if (hasattr(history, 'columns') and {'item_name', 'new_price', 'old_price', 'price_from'} <= set(history.columns)
                and len(ns) == 1 and 0 < next(iter(ns)) <= 366 and len(money) == 1
                and re.fullmatch(r'\d+|\d{1,3}(?:\.\d{3})+', money[0])):
            names = sorted(named_values(q, history['item_name'].dropna().unique()))
            if len(names) == 1:
                value, n = int(money[0].replace('.', '')), next(iter(ns))
                rows = history[history['item_name'] == names[0]]
                rows = rows[(pd.to_numeric(rows['new_price'], errors='coerce') == value)
                            & (pd.to_numeric(rows['old_price'], errors='coerce') < value)]
                dates = pd.to_datetime(rows['price_from'], errors='coerce').dropna()
                if len(dates):
                    day = dates.min().date()  # reviewed rule: first increase to that price
                    if day + dt.timedelta(days=n - 1) <= dt.date.fromisoformat(as_of):
                        before = copy.deepcopy(out)
                        out = {'type': 'percent', 'measure': 'price_effect',
                               'args': {'date': day.isoformat(), 'n': n},
                               'where': [{'field': 'item', 'op': 'eq', 'value': names[0]}]}
                        record('price_event_window_binding', 'price_event', before,
                               'one explicit catalogue item/new price/window; first recorded increase; complete window',
                               {'rulecard': cards['hieu ung tang gia'], 'schema': 'price_history',
                                'item': names[0], 'new_price': value, 'date': day.isoformat()})

    if not isinstance(out, dict) or out.get('expr') or out.get('items'):
        return out, events
    if not out.get('measure'):
        return out, events
    where = out.get('where') or []
    if isinstance(where, dict):
        where = [where]
    if not isinstance(where, list) or not all(isinstance(w, dict) for w in where):
        return spec, []

    if 'catalog' in enabled and items is not None:
        if ('dong may, hang' in cards and 'item_name' in items and groups
                and out.get('measure') in {'qty', 'revenue'} and not out.get('compare') and not out.get('by')
                and not re.search(r'\b(?:mau|khong tinh|ngoai tru|tru)\b', q)):
            models = {_model_line(x) for x in items.loc[items['item_group'].isin(groups), 'item_name'].dropna()}
            matches = sorted(named_values(q, models))
            # Do not expand explicit storage, colour or exact SKU requests.
            sku_named = any(contains(q, x) for x in items['item_name'].dropna() if _model_line(x) != x)
            if len(matches) == 1 and not sku_named and not re.search(r'\b\d+\s*gb\b', q):
                restrictions = [w for w in where if w.get('field') in {'item', 'model_line'}]
                members = {folded(x) for x in items['item_name'].dropna() if _model_line(x) == matches[0]}
                if (restrictions and all(w.get('op', 'eq') == 'eq' and
                                        (folded(w.get('value')) in members or folded(w.get('value')) == folded(matches[0]))
                                        for w in restrictions)):
                    before = copy.deepcopy(out)
                    where = [w for w in where if w.get('field') not in {'item', 'model_line'}]
                    where.append({'field': 'model_line', 'op': 'eq', 'value': matches[0]})
                    out['where'] = where
                    record('catalog_model_population', 'catalog', before,
                           'explicit model and no SKU/storage qualifier; incoming restriction belongs to that model',
                           {'rulecard': cards['dong may, hang'], 'schema': 'items.item_name'})

        number = re.search(r'\bsua bot\s+so\s+(\d+)\b', q)
        if (number and 'so sua, size bim' in cards and {'size', 'item_group'} <= set(items.columns)
                and re.search(r'\b(?:tat ca cac hang|tat ca hang|moi hang)\b', q)
                and not re.search(r'\b(?:khong tinh|ngoai tru|tru)\b', q)
                and out.get('measure') == 'qty' and not out.get('compare')
                and not any(w.get('field') in {'size', 'brand', 'item'} for w in where)):
            named = {g for g in items['item_group'].dropna().map(folded) if g and g in q}  # the product group the question names
            recorded = items[items['item_group'].map(folded).isin(named) & (items['size'].map(size_key) == number.group(1))]
            if len(recorded) and any(w.get('field') == 'item_group' and folded(w.get('value')) in named for w in where):
                before = copy.deepcopy(out)
                out['where'] = where + [{'field': 'size', 'op': 'eq', 'value': number.group(1)}]
                record('catalog_explicit_milk_number', 'catalog', before,
                       'explicit milk number across brands; recorded size values; no conflicting item/brand/size',
                       {'rulecard': cards['so sua, size bim'], 'schema': 'items.size'})

    if 'composition' not in enabled:
        return out, events
    orders = canon.get('tables', {}).get('orders')
    tradein = hasattr(orders, 'columns') and 'tradein' in orders and 'thu may cu' in cards
    simple = not any(out.get(k) for k in ('by', 'pick', 'compare', 'having'))
    if tradein and simple:
        if (re.search(r'\btien\s+thu\s+may\s+cu\b', q) and out.get('measure') == 'revenue'
                and not re.search(r'\b(?:doanh thu|dthu|trung binh|moi don)\b|%', q)
                and all(w.get('field') == 'item_group' and folded(w.get('value')) in q for w in where)):
            before = copy.deepcopy(out)
            out['measure'], out['args'], out['where'] = 'tradein_total', {}, []
            record('tradein_money_measure', 'composition', before,
                   'explicit trade-in money, not sales revenue; trade-in recorded on orders',
                   {'rulecard': cards['thu may cu'], 'schema': 'orders.tradein'})
        elif (re.search(r'\bkhach phai tra\b', q) and re.search(r'\b(?:moi don|trung binh)\b', q)
              and out.get('measure') == 'avg_order_value' and not where):
            before = copy.deepcopy(out)
            out['measure'], out['args'] = 'customer_pays', {'per_order': True}
            record('customer_payable_per_order', 'composition', before,
                   'explicit customer payable per order; order totals include trade-in deduction',
                   {'rulecard': cards['thu may cu'], 'schema': 'orders.tradein'})

    if (groups and 'dong may, hang' in cards and simple and out.get('measure') == 'avg_order_value'
            and re.search(r'\btrung binh\s+(?:moi|1|mot)\s+may\b', q)
            and re.search(r'\b(?:dien thoai|dt|may moi|phu kien)\b', q)
            and not re.search(r'\b(?:moi don|mot don|1 don|khach phai tra)\b', q)
            and not re.search(r'\b(?:chi|rieng)\s+may\s+(?:moi|cu)\b', q)
            and ('may moi' in q) == ('may cu' in q)
            and all(w.get('field') == 'item_group' for w in where)):
        before = copy.deepcopy(out)
        population = [{'field': 'item_group', 'op': 'in', 'value': groups}]
        operands = {k: {'type': 'number', 'measure': measure, 'args': {},
                        'period': copy.deepcopy(out.get('period')), 'where': copy.deepcopy(population)}
                    for k, measure in [('a', 'revenue'), ('b', 'qty')]}
        out = {'type': 'number', 'dp': 0, 'expr': {'op': 'div', **operands}}
        record('phone_average_per_unit', 'composition', before,
               'explicit average per phone, not per order; same period and all new/used phone population',
               {'rulecard': cards['dong may, hang'], 'algebra': 'revenue / phone quantity'})

    cmp = out.get('compare') or {}
    if isinstance(cmp, dict) and cmp.get('kind') == 'share':
        denominator = cmp.get('denom_where')
        if isinstance(denominator, dict) and {'field', 'value'} <= denominator.keys():
            before = copy.deepcopy(out)
            cmp['denom_where'] = [copy.deepcopy(denominator)]
            record('share_denominator_clause_list', 'composition', before,
                   'single complete denominator predicate; normalize container without changing predicate',
                   'dsl_executor:compare.denom_where is a list')
        if (groups and 'dong may, hang' in cards and out.get('measure') in {'qty', 'order_count'}
                and re.search(r'\btong so may\b', q)
                and not re.search(r'\b(?:may moi|may cu|phu kien)\b', q)
                and any(w.get('field') == 'brand' and contains(q, w.get('value')) for w in where)
                and all(w.get('field') in {'brand', 'item_group'} for w in where)):
            before = copy.deepcopy(out)
            population = {'field': 'item_group', 'op': 'in', 'value': groups}
            out['measure'] = 'qty'
            out['where'] = [w for w in where if w.get('field') == 'brand'] + [copy.deepcopy(population)]
            cmp['denom_where'] = [copy.deepcopy(population)]
            record('phone_quantity_share_population', 'composition', before,
                   'explicit brand share of all phone units; numerator and denominator share phone population',
                   {'rulecard': cards['dong may, hang'], 'schema': 'items.item_group'})
    return out, events


def propose(spec, question, canon, as_of, enabled=None):
    try:
        return _propose(spec, question, canon, as_of, FAMILIES if enabled is None else enabled)
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
        # Evidence unavailable or malformed means unknown, preserving prior behavior.
        return spec, []
