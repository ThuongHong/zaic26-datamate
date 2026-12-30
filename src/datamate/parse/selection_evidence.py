"""Question/schema/rulebook evidence for selection. No evaluation-label inputs."""
import copy
import re
from functools import lru_cache

from datamate.exec.period import resolve
from datamate.exec.spec import validate
from datamate.guard import COMPATIBLE, SEP, TRAIN, parse_rulebook
from datamate.parse.question_contract import _plain


def folded(text):
    return re.sub(r'[*`_]', '', _plain(text))


def size_key(value):
    return re.sub(r'^(?:size|so)\s+', '', folded(value)).strip()


def catalog(canon):
    table = canon.get('tables', {}).get('items')
    return table if hasattr(table, 'columns') else None


@lru_cache(maxsize=8)
def reviewed_cards(text):
    try:
        sections = parse_rulebook(text)
    except (ValueError, TypeError):
        return {}
    cards = {}
    for section, label in (
        ('5. Kho, nhập hàng, giá vốn', 'Mặt hàng hết hàng cuối ngày'),
        ('Sửa xe', 'Khách quen, xe tới nhiều lần'),
        ('Mẹ và bé', 'Số sữa, size bỉm'),
        ('Cửa hàng điện thoại', 'Thu máy cũ'),
        ('Cửa hàng điện thoại', 'Dòng máy, hãng'),
    ):
        row = sections.get(section, {}).get('rows', {}).get(label)
        accepted = {TRAIN.get(section + SEP + label)}
        accepted.update(r['hash'] for r in COMPATIBLE if r['section'] == section and r['row'] == label)
        if row and row['hash'] in accepted:
            cards[label] = {'ref': section + SEP + label, 'sha12': row['hash']}
    return cards


def temporal_extent(question):
    q = folded(question)
    if 'hom nay' not in q or re.search(r'\b(?:khong tinh|tru|bo)\s+hom nay\b', q):
        return None
    if re.search(r'\b(?:chi(?:\s+tinh)?|rieng)\s+hom nay\b|\bhom nay\s+thoi\b|\b(?:so voi|so sanh|chenh lech)\b', q):
        return None
    days = {int(n) for n in re.findall(r'\b(\d+)\s+ngay\s+(?:qua|gan\s+nhat|gan\s+day|vua\s+qua)\b', q)}
    if len(days) == 1 and 0 < next(iter(days)) <= 366:
        return {'kind': 'last_n_days', 'n': next(iter(days))}
    if 'nam nay' in q and re.search(r'\b(?:toi|den)\s+hom nay\b', q) and not re.search(r'\b(?:so voi|nam truoc|nam ngoai)\b', q):
        return {'kind': 'ytd'}
    return None


def restore_temporal_scope(raw_spec, prepared, question, as_of):
    """Return a proposed period-only rollback, justified without answer values."""
    expected = temporal_extent(question)
    if not expected or not isinstance(raw_spec, dict) or not isinstance(prepared, dict):
        return prepared, []
    if prepared.get('period') != {'kind': 'today'} or raw_spec.get('compare') or raw_spec.get('items') or raw_spec.get('expr'):
        return prepared, []
    period = raw_spec.get('period')
    if not isinstance(period, dict) or period.get('kind') not in {'last_n_days', 'ytd', 'range'}:
        return prepared, []
    try:
        start, end = resolve(period, as_of)
        expected_start, expected_end = resolve(expected, as_of)
        if (start, end) != (expected_start, expected_end) or start >= end:
            return prepared, []
        proposal = copy.deepcopy(prepared)
        proposal['period'] = copy.deepcopy(period)
        validate(copy.deepcopy(proposal))
    except (TypeError, ValueError, KeyError):
        return prepared, []
    event = {'rule': 'preserve_inclusive_temporal_extent', 'path': '$.period',
             'precondition': 'explicit inclusive interval equals raw resolved interval; legacy narrowed it to today',
             'provenance': 'question_explicit+executor_period_algebra',
             'before': prepared['period'], 'after': copy.deepcopy(period), 'post_validation': 'accepted'}
    return proposal, [event]


def bind_evidence(question, canon):
    q, rb = folded(question), folded(canon.get('_rulebook_text', ''))
    evidence = []
    cards = reviewed_cards(canon.get('_rulebook_text', ''))

    def add(rule, payload, source):
        evidence.append({'rule': rule, 'constraint': payload, 'provenance': source})

    if (re.search(r'\b(?:may|bao nhieu|so)\s+mat hang\b', q)
            and re.search(r'\b(?:chay hang|het hang)\b', q)
            and not re.search(r'\bban chay\b', q)
            and not re.search(r'\b(?:khong|chua)\s+(?:chay|het)\s+hang\b', q)
            and 'Mặt hàng hết hàng cuối ngày' in cards
            and 'mat hang het hang cuoi ngay' in rb and 'ton kho bang 0' in rb):
        add('stockout_predicate', {'having': {'op': 'eq', 'value': 0}}, 'question_explicit+runtime_rulebook:stockout')

    if (re.search(r'\b(?:bao nhieu|may|so)\s+(?:o\s+do|orders?)\b', q)
            and not re.search(r'%|\b(?:phan tram|ti le|ty le|trung binh)\b', q)):
        add('counted_order_entity', {'measures': ['order_count', 'status_count']}, 'question_explicit:counted_order_noun')

    # "tiệm mình / quán mình" is the owner's own shop (Vietnamese possessive), not a customer named Minh
    if (re.search(r'\b(?:tiem|quan|shop|cua hang)\s+(?:minh|mik|toi|chung toi)\b', q)
            and not re.search(r'\b(?:khach|customer)\b', q)):
        add('whole_business_scope', {'forbid_unmentioned_customer': True, 'question': q}, 'question_explicit:whole_business_possessive')

    weekdays = set(re.findall(r'\bngay\s+thu\s+([2-7])\b(?!\s*[/\-])', q))
    if len(weekdays) == 1 and not re.search(r'\b(?:khong tinh|tru|bo|khong chi)\b', q):
        add('weekday_encoding', {'field': 'weekday', 'value': int(next(iter(weekdays))) - 1}, 'question_explicit+executor:Monday=1')

    if (re.search(r'\b(?:xe|bien so)\b', q) and re.search(r'\b2\s+lan\s+tro\s+len+\b', q)
            and 'Khách quen, xe tới nhiều lần' in cards):
        add('paid_repeat_visits', {'measure': 'repeat_plates'}, 'question_explicit+runtime_rulebook:paid_repeat_vehicles')

    items = catalog(canon)
    if items is not None and 'item_group' in items:
        groups = {folded(x) for x in items['item_group'].dropna().unique()}
        devices = sorted(g for g in groups if g.startswith('may '))  # the catalogue's device groups (new / used phones)
        if ('may moi' in q and 'may cu' in q and 'dien thoai' in q and len(devices) >= 2 and 'Dòng máy, hãng' in cards):
            add('phone_population', {'groups': devices}, 'question_explicit+schema:item_group+runtime_rulebook:phones')

    size = re.search(r'\bso\s+(\d+)\b', q)
    if (size and re.search(r'\b(?:moi hang|tat ca cac hang|tat ca hang)\b', q)
            and items is not None and {'size', 'item_name'} <= set(items.columns)
            and 'Số sữa, size bỉm' in cards):
        names = {folded(n) for n in items.loc[items['size'].map(size_key) == size.group(1), 'item_name'].dropna()}
        if len(names) > 1:
            add('cross_brand_size_scope', {'size': size.group(1), 'catalog_items': sorted(names)}, 'question_explicit+schema:size+runtime_rulebook:size')
            if 'brand' in items:
                brands = {folded(v) for v in items.loc[items['size'].map(size_key) == size.group(1), 'brand'].dropna()}
                evidence[-1]['constraint']['catalog_brands'] = sorted(brands)

    orders = canon.get('tables', {}).get('orders')
    if (re.search(r'\bkhach\s+phai\s+tra\b', q) and re.search(r'\b(?:moi don|trung binh)\b', q)
            and hasattr(orders, 'columns') and 'tradein' in orders
            and 'Thu máy cũ' in cards):
        add('customer_payable_average', {'measure': 'customer_pays', 'per_order': True}, 'question_explicit+schema:tradein+runtime_rulebook:customer_pays')
    for binding in evidence:
        binding['reviewed_rulecards'] = cards
    return evidence


def selection_violations(spec, evidence):
    if not isinstance(spec, dict) or not spec.get('measure') or spec.get('items') or spec.get('expr'):
        return []
    where = spec.get('where') or []
    if isinstance(where, dict):
        where = [where]
    issues = []
    for binding in evidence:
        rule, c, failed = binding['rule'], binding['constraint'], False
        if rule == 'stockout_predicate' and spec.get('measure') == 'stock':
            failed = spec.get('by') != 'item' or (spec.get('pick') or {}).get('output') != 'count'
            predicate = spec.get('having') or {}
            op, value = predicate.get('op'), predicate.get('value')
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                # Excluding zero contradicts the requested population. A broader
                # predicate containing zero is underconstrained, not a hard fail.
                accepts_zero = {'eq': value == 0, 'gt': 0 > value, 'gte': 0 >= value,
                                'lt': 0 < value, 'lte': 0 <= value}
                failed |= op in accepts_zero and not accepts_zero[op]
        elif rule == 'counted_order_entity':
            failed = spec.get('measure') not in c['measures']
        elif rule == 'whole_business_scope':
            for w in where:
                if not isinstance(w, dict) or w.get('field') != 'customer' or w.get('op', 'eq') not in {'eq', 'in'}:
                    continue
                values = w.get('value') if w.get('op') == 'in' else [w.get('value')]
                if any(folded(v) not in c['question'] for v in values):
                    failed = True
        elif rule == 'weekday_encoding':
            clauses = [w for w in where if isinstance(w, dict) and w.get('field') == 'weekday']
            def same_day(w, expected=c['value']):
                return ((w.get('op', 'eq') == 'eq' and w.get('value') == expected)
                        or (w.get('op') == 'in' and isinstance(w.get('value'), list) and w['value'] and set(w['value']) == {expected}))
            failed = not clauses or any(not same_day(w) for w in clauses)
        elif rule == 'paid_repeat_visits':
            equivalent = (spec.get('measure') == 'order_count' and spec.get('by') == 'plate'
                          and {'field': 'warranty', 'op': 'eq', 'value': False} in where)
            failed = spec.get('measure') != 'repeat_plates' and not equivalent
        elif rule == 'phone_population' and spec.get('measure') == 'qty':
            groups = set()
            for w in where:
                if isinstance(w, dict) and w.get('field') == 'item_group' and w.get('op', 'eq') in {'eq', 'in'}:
                    groups.update(folded(v) for v in (w['value'] if w.get('op') == 'in' else [w['value']]))
            failed = groups != set(c['groups'])
        elif rule == 'cross_brand_size_scope' and spec.get('measure') == 'qty':
            sizes, item_names = [], []
            for w in where:
                if not isinstance(w, dict):
                    continue
                if w.get('field') == 'size' and w.get('op', 'eq') == 'eq':
                    sizes.append(size_key(w.get('value')))
                if w.get('field') == 'item' and w.get('op', 'eq') in {'eq', 'in'}:
                    item_names.extend(folded(v) for v in (w['value'] if w.get('op') == 'in' else [w['value']]))
            wanted_items = set(c['catalog_items'])
            complete_items = (wanted_items <= set(item_names) if sizes and all(v == c['size'] for v in sizes)
                              else set(item_names) == wanted_items)
            failed = (not sizes and not complete_items) or any(v != c['size'] for v in sizes)
            failed |= bool(item_names) and not complete_items
            for w in where:
                if isinstance(w, dict) and w.get('field') == 'brand' and c.get('catalog_brands'):
                    values = w['value'] if w.get('op') == 'in' else [w.get('value')]
                    if w.get('op', 'eq') in {'eq', 'in'} and {folded(v) for v in values} != set(c['catalog_brands']):
                        failed = True
        elif rule == 'customer_payable_average':
            failed = spec.get('measure') != c['measure'] or (spec.get('args') or {}).get('per_order') is not True
        if failed:
            issues.append({'path': '$', 'constraint': rule, 'evidence': copy.deepcopy(binding)})
    return issues
