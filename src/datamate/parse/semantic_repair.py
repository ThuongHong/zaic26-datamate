"""Transactional AST transformations; no question IDs, labels, or answer values."""
import copy
from dataclasses import dataclass, field

from datamate.exec.spec import SpecError, validate
from datamate.parse.question_contract import _plain


@dataclass
class RepairResult:
    spec: dict
    events: list[dict] = field(default_factory=list)
    post_valid: bool = False
    error: str | None = None


def ast_nodes(spec, path='$'):
    if not isinstance(spec, dict):
        return
    yield path, spec
    items = spec.get('items') if isinstance(spec.get('items'), list) else []
    expr = spec.get('expr') if isinstance(spec.get('expr'), dict) else {}
    comparison = spec.get('compare') if isinstance(spec.get('compare'), dict) else {}
    for i, node in enumerate(items):
        yield from ast_nodes(node, f'{path}.items[{i}]')
    for key in ('a', 'b'):
        yield from ast_nodes(expr.get(key), f'{path}.expr.{key}')
    yield from ast_nodes(comparison.get('other'), f'{path}.compare.other')


def output_type(spec):
    """A picked dimension determines the result domain independently of Gold."""
    pick, by = spec.get('pick') or {}, spec.get('by')
    if not isinstance(pick, dict) or not isinstance(by, str) or not isinstance(pick.get('k', 1), int):
        return None
    if not by or not pick or pick.get('output', 'key') != 'key' or spec.get('compare'):
        return None
    if pick.get('k', 1) > 1:
        return 'list'
    # Hour projections expose integer hours after sorting, not entity names.
    if by == 'hour':
        return 'number'
    return 'date' if by in {'day', 'week', 'month'} else 'string'


def hard_violations(spec, contract):
    violations = []
    for path, node in ast_nodes(spec):
        # An expression operand or list member has its own time/filter scope.
        # Only constraints proven to apply to the root are imposed here.
        expected = output_type(node)
        if expected and node.get('type') != expected:
            violations.append({'path': path, 'constraint': 'output_domain', 'expected': expected})
    if spec.get('type') not in {'unsupported', 'unanswerable'}:
        for w in spec.get('where') or []:
            if isinstance(w, dict) and w.get('field') in contract.forbidden_filters:
                violations.append({'path': '$.where', 'constraint': 'unsupported_filter', 'field': w['field']})
        if contract.comparison_periods and (spec.get('compare') or {}).get('kind') in {'pct_change', 'diff'}:
            expected = contract.comparison_periods
            if spec.get('period') != expected[0] or spec['compare'].get('vs') != expected[1]:
                violations.append({'path': '$.compare', 'constraint': 'explicit_comparison_operands'})
        if contract.comparison_target_where and (spec.get('compare') or {}).get('kind') == 'pct_vs':
            for location, clauses in [('where', contract.comparison_target_where), ('compare', contract.comparison_base_where)]:
                actual = spec.get('where', []) if location == 'where' else spec['compare'].get('where', [])
                if any(w not in actual for w in clauses):
                    violations.append({'path': '$.' + location, 'constraint': 'explicit_comparison_operands'})
    return violations


def _transform(spec, contract, canon):
    original, out = copy.deepcopy(spec), copy.deepcopy(spec)
    events = []

    def record(rule, path, before, after, condition, provenance):
        if before != after:
            events.append({'rule': rule, 'path': path, 'precondition': condition,
                           'provenance': provenance, 'before': before, 'after': copy.deepcopy(after)})

    for path, node in ast_nodes(out):
        before = copy.deepcopy(node)
        expected = output_type(node)
        if expected and node.get('type') in {'date', 'string', 'number', 'list'}:
            node['type'] = expected
        record('picked_output_domain', path, before, node, 'key projection over a typed grouping dimension', 'dsl_type_system')

        args = node.get('args') or {}
        age = args.get('debt_age')
        if node.get('measure') in {'debt_left', 'debt_age'} and isinstance(age, dict):
            op, value = age.get('op'), age.get('value')
            if op is None:
                pairs = [(k, age[k]) for k in ('eq', 'gt', 'gte', 'lt', 'lte') if k in age]
                if len(pairs) == 1:
                    op, value = pairs[0]
            if op in {'eq', 'gt', 'gte', 'lt', 'lte'} and isinstance(value, (int, float)) and not isinstance(value, bool):
                before = copy.deepcopy(node)
                clause = {'field': 'debt_age', 'op': op, 'value': value}
                existing = [w for w in node.get('where') or [] if w.get('field') == 'debt_age']
                if not existing or existing == [clause]:
                    node['where'] = [w for w in node.get('where') or [] if w.get('field') != 'debt_age'] + [clause]
                    node['args'].pop('debt_age')
                    record('debt_age_argument_to_filter', path, before, node, 'one unambiguous numeric debt-age predicate; no conflicting filter', 'dsl_executor:where.debt_age')

        # The executor reads base_unit for quantity; alias only if schema values
        # confirm this is a base unit, not an unverified packing-unit conversion.
        unit = args.get('unit')
        if node.get('measure') == 'qty' and unit and not args.get('base_unit'):
            known = set()
            for table in canon.get('tables', {}).values():
                if hasattr(table, 'columns') and 'base_unit' in table.columns:
                    known.update(_plain(x) for x in table['base_unit'].dropna().unique())
            if _plain(unit) in known:
                before = copy.deepcopy(node)
                node['args']['base_unit'] = node['args'].pop('unit')
                record('quantity_base_unit_alias', path, before, node, 'unit occurs as a recorded base_unit', 'schema_derived')

        rb = _plain(canon.get('_rulebook_text', ''))
        if (node.get('type') == 'percent' and node.get('measure') == 'status_count'
                and args.get('status') == 'cancelled' and not node.get('compare')
                and 'ti le don huy trong ky' in rb and 'moi trang thai' in rb):
            before = copy.deepcopy(node)
            node['measure'] = 'cancel_rate'
            node['args'].pop('status')
            record('cancelled_count_to_rate', path, before, node, 'percent applied to cancelled count; current rulebook defines all-status denominator', 'runtime_rulebook:ti_le_don_huy')

    cmp = out.get('compare') or {}
    if cmp.get('kind') == 'pct_vs' and contract.comparison_target_where:
        before = copy.deepcopy(out)
        for location, clauses in [('target', contract.comparison_target_where), ('base', contract.comparison_base_where)]:
            old = out.get('where', []) if location == 'target' else cmp.get('where', [])
            fields = {w['field'] for w in clauses}
            new = [w for w in old if w.get('field') not in fields] + copy.deepcopy(clauses)
            if location == 'target':
                out['where'] = new
            else:
                cmp['where'] = new
        record('comparison_operand_binding', '$', before, out, 'contract explicitly binds both operands', 'question_explicit')
    if cmp.get('kind') in {'pct_change', 'diff'} and contract.comparison_periods:
        before = copy.deepcopy(out)
        out['period'], cmp['vs'] = copy.deepcopy(contract.comparison_periods)
        record('comparison_period_binding', '$', before, out, 'two explicit month operands separated by comparison connective', 'question_explicit')

    try:
        validate(copy.deepcopy(out))
        violations = hard_violations(out, contract)
        if violations:
            raise SpecError(str(violations))
    except (SpecError, TypeError, ValueError, KeyError) as e:
        for event in events:
            event['post_validation'] = 'rejected'
        return RepairResult(original, events, False, str(e))
    for event in events:
        event['post_validation'] = 'accepted'
    return RepairResult(out, events, True)


def transform(spec, contract, canon):
    try:
        return _transform(spec, contract, canon)
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        return RepairResult(copy.deepcopy(spec), [], False, f'{type(e).__name__}: {e}')
