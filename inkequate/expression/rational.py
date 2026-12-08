"""Conservative comparison of low-degree univariate rational expressions.

The generic polynomial comparison in :mod:`inkequate.expression.expr` rejects
every fraction whose denominator contains a variable.  Reduction lessons need
more: two boards can simplify to the same value while their *original*
denominators exclude different values.  This module keeps the comparison exact
(``Fraction`` coefficients, no floating point) and treats every denominator it
cannot fully verify as a reason to hand the pair back to the teacher.

Domain restrictions are the *set* of rational roots of the denominator
polynomials.  A repeated factor therefore restricts the value only once,
matching how a domain is written on the board.
"""

from fractions import Fraction
from math import gcd

from .expr import OutsidePolynomial, add, multiply, walk

MAX_DEGREE = 8
MAX_DENOMINATORS = 12


class OutsideRational(ValueError):
    """The tree is outside the supported univariate rational rules."""


# ---------------------------------------------------------------------------
# Small polynomial utilities.  A polynomial maps a term tuple to a Fraction,
# matching the representation used in expr.py.
# ---------------------------------------------------------------------------

def poly_degree(poly):
    return max((len(term) for term in poly), default=0)


def strip_constant_factor(coefficients):
    """Return primitive integer coefficients with a positive leading sign."""
    values = [value for value in coefficients if value]
    if not values:
        return [0]
    common = 0
    for value in values:
        common = gcd(common, abs(value.numerator))
        common = gcd(common, value.denominator)
    factor = Fraction(common, 1)
    result = [int(value / factor) for value in coefficients]
    if result[-1] < 0:
        result = [-value for value in result]
    return result


def evaluate(coefficients, point):
    total = Fraction(0)
    for value in reversed(coefficients):
        total = total * point + value
    return total


def divisors(value):
    value = abs(value)
    return {divisor for divisor in range(1, value + 1) if value % divisor == 0}


def rational_roots(coefficients):
    """Find every distinct rational root via the rational root theorem.

    The theorem enumerates candidates from the leading and constant
    coefficients, so nothing is approximated and irrational roots are never
    guessed.  Repeated roots are returned once, but divided out completely so
    the remainder faithfully represents the remaining factors.
    """
    primitive = strip_constant_factor(coefficients)
    roots = set()
    # Factor out every copy of x first; it is still a single excluded value.
    shifted = primitive
    while shifted and shifted[0] == 0:
        roots.add(Fraction(0))
        shifted = shifted[1:]
    remaining = shifted
    while len(remaining) > 1:
        constant, leading = remaining[0], remaining[-1]
        found = None
        for numerator in divisors(constant):
            for denominator in divisors(leading):
                for candidate in (Fraction(numerator, denominator),
                                  Fraction(-numerator, denominator)):
                    if candidate not in roots and evaluate(remaining, candidate) == 0:
                        found = candidate
                        break
                if found is not None:
                    break
            if found is not None:
                break
        if found is None:
            break
        roots.add(found)
        # Divide the factor out completely, including repeated copies.
        next_piece = divide_out_root(remaining, found)
        while len(next_piece) > 1 and evaluate(next_piece, found) == 0:
            next_piece = divide_out_root(next_piece, found)
        remaining = next_piece
    return roots, remaining


def divide_out_root(coefficients, root):
    """Divide a polynomial by the linear factor ``(x - root)`` exactly once."""
    # Synthetic division on coefficients stored from the constant term upward:
    # q[k] = c[k+1] + root * q[k+1], starting with q[n-1] = c[n].
    top = len(coefficients) - 1
    quotient = [Fraction(0)] * top
    quotient[top - 1] = coefficients[top]
    for degree in range(top - 1, 0, -1):
        quotient[degree - 1] = coefficients[degree] + root * quotient[degree]
    return strip_constant_factor(quotient)


def roots_of(coefficients):
    """Return ``(roots, fully_known)`` for one denominator polynomial."""
    roots, remainder = rational_roots(coefficients)
    if len(remainder) <= 1:
        return roots, True
    if len(remainder) == 2:
        # A surviving linear factor always has one exact rational root.
        linear = Fraction(-remainder[0], remainder[1])
        return roots | {linear}, True
    # An irreducible (or otherwise not fully factorable over Q) factor of
    # degree >= 2: its zeros cannot be offered as verifiable excluded values.
    return roots, False


def dense_coefficients(poly, variable):
    return [poly.get((variable,) * degree, Fraction(0))
            for degree in range(poly_degree(poly) + 1)]


# ---------------------------------------------------------------------------
# Tree -> rational function
# ---------------------------------------------------------------------------

def has_fraction(tree):
    return any(part["kind"] == "frac" for part in walk(tree))


def as_polynomial(part, variable):
    kind, value, children = part["kind"], part["value"], part["children"]
    if kind == "atom":
        if value.isdecimal():
            poly = {(): Fraction(value)} if value != "0" else {}
        else:
            if variable[0] is not None and variable[0] != value:
                raise OutsideRational("Only one variable is supported.")
            variable[0] = value
            poly = {(value,): Fraction(1)}
    elif kind == "binary":
        left = as_polynomial(children["left"], variable)
        right = as_polynomial(children["right"], variable)
        if value == "*":
            poly = multiply(left, right)
        else:
            poly = add(left, right, -1 if value == "-" else 1)
    elif kind == "scripts" and "sub" not in children:
        base = as_polynomial(children["base"], variable)
        exponent = children["sup"]
        if exponent["kind"] != "atom" or not exponent["value"].isdecimal():
            raise OutsideRational("Exponents must be fixed whole numbers.")
        power = int(exponent["value"])
        if not 1 <= power <= 8:
            raise OutsideRational("Powers are bounded to positive whole exponents.")
        poly = {(): Fraction(1)}
        for _ in range(power):
            poly = multiply(poly, base)
    else:
        raise OutsideRational("Roots, subscripts and other structures are not rational forms.")
    if poly_degree(poly) > MAX_DEGREE:
        raise OutsideRational(f"Polynomial degree is bounded to {MAX_DEGREE}.")
    return poly


def as_rational(part, variable, denominator_nodes):
    kind, value, children = part["kind"], part["value"], part["children"]
    if kind == "frac":
        top_num, top_den, top_factors = as_rational(children["top"], variable, denominator_nodes)
        bottom_num, bottom_den, bottom_factors = as_rational(
            children["bottom"], variable, denominator_nodes)
        if not bottom_num:
            raise OutsideRational("A denominator cannot be zero.")
        # (top_num/top_den) / (bottom_num/bottom_den)
        numerator = multiply(top_num, bottom_den)
        denominator = multiply(top_den, bottom_num)
        # Restrictions introduced at this bar: the written denominator's own
        # factors, plus every denominator nested inside it.
        local_factors = [bottom_num, *bottom_factors]
        denominator_nodes.append({"node": part["id"], "factors": local_factors})
        # Denominators nested inside the numerator also forbid values, and
        # remain attached to their own fraction bar for locating them.
        return numerator, denominator, [*top_factors, *bottom_factors, bottom_num]
    if kind == "atom":
        return as_polynomial(part, variable), {(): Fraction(1)}, []
    if kind == "binary":
        left_num, left_den, left_factors = as_rational(
            children["left"], variable, denominator_nodes)
        right_num, right_den, right_factors = as_rational(
            children["right"], variable, denominator_nodes)
        if value == "*":
            return (multiply(left_num, right_num), multiply(left_den, right_den),
                    [*left_factors, *right_factors])
        if value == "-":
            right_num = multiply({(): Fraction(-1)}, right_num)
        common = multiply(left_den, right_den)
        return (add(multiply(left_num, right_den), multiply(right_num, left_den)),
                common, [*left_factors, *right_factors])
    if kind == "scripts" and "sub" not in children:
        return as_polynomial(part, variable), {(): Fraction(1)}, []
    raise OutsideRational("This structure is not a supported rational expression.")


def analyze(tree):
    """Return the rational function and verified domain description of a tree."""
    variable = [None]
    denominator_nodes = []
    try:
        numerator, denominator, _ = as_rational(tree, variable, denominator_nodes)
    except OutsidePolynomial as exc:
        raise OutsideRational("Outside the bounded rational rules.") from exc
    if len(denominator_nodes) > MAX_DENOMINATORS:
        raise OutsideRational("Too many nested denominators.")
    name = variable[0] if variable[0] is not None else "x"
    # A nested bar can be reached through several containing expressions;
    # keep one record per original denominator node.
    unique_nodes = {}
    for entry in denominator_nodes:
        unique_nodes.setdefault(entry["node"], entry["factors"])
    excluded, fully_known, roots_at = set(), True, {}
    denominator_report = []
    for node_id, factors in unique_nodes.items():
        node_roots, node_known = set(), True
        for factor in factors:
            coefficients = dense_coefficients(factor, name)
            roots, known = roots_of(coefficients)
            node_known = node_known and known
            for root in roots:
                roots_at.setdefault(root, node_id)
            node_roots.update(roots)
        fully_known = fully_known and node_known
        excluded.update(node_roots)
        denominator_report.append({"node": node_id, "roots": node_roots,
                                   "fully_known": node_known})
    domain = {
        "variable": name,
        "excluded": excluded,
        "fully_known": fully_known,
        "denominators": denominator_report,
        "roots_at": roots_at,
    }
    return numerator, denominator, domain


# ---------------------------------------------------------------------------
# Public comparison
# ---------------------------------------------------------------------------

def format_value(value):
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def domain_payload(domain):
    return {
        "variable": domain["variable"],
        "excluded": [format_value(value) for value in sorted(domain["excluded"])],
        "fully_known": domain["fully_known"],
        "denominators": [
            {"node": entry["node"],
             "excluded": [format_value(value) for value in sorted(entry["roots"])],
             "fully_known": entry["fully_known"]}
            for entry in domain["denominators"]
        ],
    }


def variable_of(tree):
    names = {part["value"] for part in walk(tree)
             if part["kind"] == "atom" and not part["value"].isdecimal()}
    if len(names) > 1:
        raise OutsideRational("Only one variable is supported.")
    return next(iter(names), None)


def compare_rational(left, right):
    """Compare two trees, checking both their value and their real domain."""
    if not (has_fraction(left) or has_fraction(right)):
        from .expr import compare
        return compare(left, right)
    try:
        left_name, right_name = variable_of(left), variable_of(right)
    except OutsideRational as exc:
        return {"result": "unknown",
                "detail": f"Outside the supported univariate rational rules: {exc}"}
    if left_name is not None and right_name is not None and left_name != right_name:
        return {"result": "different",
                "detail": f"The expressions use different variables ({left_name} and {right_name})."}
    try:
        left_num, left_den, left_domain = analyze(left)
        right_num, right_den, right_domain = analyze(right)
    except OutsideRational as exc:
        return {"result": "unknown",
                "detail": f"Outside the supported univariate rational rules: {exc}"}

    if multiply(left_num, right_den) != multiply(right_num, left_den):
        return {"result": "different",
                "detail": "The rational expressions take different values."}

    if not (left_domain["fully_known"] and right_domain["fully_known"]):
        return {"result": "unknown",
                "detail": "The values agree, but a denominator with no verifiable rational "
                          "roots keeps the full domain from being checked. Ask the teacher to review."}

    if left_domain["excluded"] == right_domain["excluded"]:
        values = ", ".join(format_value(value) for value in sorted(left_domain["excluded"]))
        detail = ("Identical values and identical domain."
                  if not values else
                  f"Identical values and identical domain (excluding {left_domain['variable']} = {values}).")
        return {"result": "equivalent", "detail": detail,
                "domains": {"left": domain_payload(left_domain),
                            "right": domain_payload(right_domain)}}

    only_left = left_domain["excluded"] - right_domain["excluded"]
    only_right = right_domain["excluded"] - left_domain["excluded"]
    if only_left:
        witness, side, domain = next(iter(only_left)), "left", left_domain
    else:
        witness, side, domain = next(iter(only_right)), "right", right_domain
    denominator_node = domain["roots_at"].get(witness)
    return {
        "result": "domain-different",
        "detail": (
            f"The values agree wherever both are defined, but the domains differ: "
            f"{domain['variable']} = {format_value(witness)} is excluded by the {side} "
            f"board's original denominator and is not excluded on the other side."
        ),
        "domains": {"left": domain_payload(left_domain), "right": domain_payload(right_domain)},
        "witness": {"side": side, "value": format_value(witness), "node": denominator_node},
    }
