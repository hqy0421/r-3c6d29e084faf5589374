"""Domain-aware comparison of low-degree univariate rational expressions."""

import unittest

from inkequate.classroom.variants import classify
from inkequate.expression.expr import node
from inkequate.expression.rational import (
    OutsideRational, analyze, compare_rational, rational_roots,
)
from fractions import Fraction


def atom(value):
    return node("atom", value=str(value))


def variable(name="x"):
    return node("atom", value=name)


def binary(operator, left, right):
    return node("binary", value=operator, left=left, right=right)


def frac(top, bottom):
    return node("frac", top=top, bottom=bottom)


def power(base, exponent):
    return node("scripts", base=base, sup=atom(exponent))


def linear(constant, name="x"):
    return binary("-", variable(name), atom(constant))


class RationalRootTest(unittest.TestCase):
    def test_roots_are_distinct_and_exact(self):
        # (x-1)(x-2)(x-2) = x^3 - 5x^2 + 8x - 4, repeated root counted once
        coefficients = [Fraction(v) for v in (-4, 8, -5, 1)]
        roots, remainder = rational_roots(coefficients)
        self.assertEqual(roots, {Fraction(1), Fraction(2)})
        self.assertEqual(len(remainder), 1)

    def test_zero_and_fractional_roots(self):
        # 2x(x - 1/2) = 2x^2 - x
        roots, remainder = rational_roots([Fraction(0), Fraction(-1), Fraction(2)])
        self.assertEqual(roots, {Fraction(0), Fraction(1, 2)})
        self.assertEqual(len(remainder), 1)

    def test_irreducible_quadratic_is_not_fully_known(self):
        # x^2 + 1 has no rational roots; the quadratic must survive.
        roots, remainder = rational_roots([Fraction(1), Fraction(0), Fraction(1)])
        self.assertEqual(roots, set())
        self.assertEqual(len(remainder), 3)


class DomainComparisonTest(unittest.TestCase):
    def reduced_pair(self):
        # (x-1) / ((x-1)(x-2))  versus  1 / (x-2)
        original = frac(binary("-", variable(), atom(1)),
                        binary("*", linear(1), linear(2)))
        reduced = frac(atom(1), linear(2))
        return original, reduced

    def test_reduction_reports_verifiable_excluded_value_and_denominator(self):
        original, reduced = self.reduced_pair()
        result = compare_rational(original, reduced)
        self.assertEqual(result["result"], "domain-different")
        self.assertEqual(result["witness"]["value"], "1")
        denominator_id = original["id"]
        self.assertEqual(result["witness"]["node"], denominator_id)
        self.assertEqual(result["domains"]["left"]["excluded"], ["1", "2"])
        self.assertEqual(result["domains"]["right"]["excluded"], ["2"])
        self.assertTrue(result["domains"]["left"]["fully_known"])

    def test_repeated_factor_restricts_only_once_and_matching_domain_is_equivalent(self):
        # (x-2) / (x-2)^2  versus  1 / (x-2): same value, same domain set {2}
        repeated = frac(linear(2), power(linear(2), 2))
        result = compare_rational(repeated, frac(atom(1), linear(2)))
        self.assertEqual(result["result"], "equivalent")
        _, _, domain = analyze(repeated)
        self.assertEqual(domain["excluded"], {Fraction(2)})

    def test_equal_value_and_equal_domain_marked_equivalent(self):
        original, _ = self.reduced_pair()
        reordered = frac(binary("-", variable(), atom(1)),
                         binary("*", linear(2), linear(1)))
        result = compare_rational(original, reordered)
        self.assertEqual(result["result"], "equivalent")
        self.assertEqual(result["domains"]["left"]["excluded"], ["1", "2"])

    def test_values_that_differ_are_different_even_with_same_denominator(self):
        first = frac(atom(1), linear(2))
        second = frac(atom(1), linear(3))
        self.assertEqual(compare_rational(first, second)["result"], "different")

    def test_different_variables_are_different(self):
        result = compare_rational(frac(variable("x"), variable("x")),
                                  frac(variable("y"), variable("y")))
        self.assertEqual(result["result"], "different")

    def test_nested_fraction_keeps_every_original_denominator(self):
        # (1/x) / (1/x + 1)  versus  1/(x+1): the left board also excludes x=0
        inner = frac(atom(1), variable())
        nested = frac(inner, binary("+", inner, atom(1)))
        flat = frac(atom(1), binary("+", variable(), atom(1)))
        result = compare_rational(nested, flat)
        self.assertEqual(result["result"], "domain-different")
        self.assertEqual(result["witness"]["value"], "0")
        self.assertEqual(len(result["domains"]["left"]["denominators"]), 2)

    def test_unverifiable_domain_is_left_to_the_teacher(self):
        denominator = binary("+", power(variable(), 2), atom(1))
        first = frac(atom(1), denominator)
        second = frac(atom(2), binary("+", binary("*", atom(2), power(variable(), 2)), atom(2)))
        result = compare_rational(first, second)
        self.assertEqual(result["result"], "unknown")
        self.assertNotIn("witness", result)

    def test_partly_verifiable_denominator_still_defers_to_teacher(self):
        # (x^2+1)(x-2) has one known root but one unverifiable factor
        mixed = binary("*", binary("+", power(variable(), 2), atom(1)), linear(2))
        first = frac(atom(1), mixed)
        second = frac(atom(3), binary("*", atom(3), mixed))
        self.assertEqual(compare_rational(first, second)["result"], "unknown")

    def test_fraction_free_trees_keep_polynomial_behaviour(self):
        self.assertEqual(compare_rational(variable(), variable())["result"], "same-structure")
        self.assertEqual(
            compare_rational(binary("+", variable(), atom(1)),
                             binary("+", atom(1), variable()))["result"],
            "equivalent",
        )

    def test_roots_and_radicals_remain_outside_scope(self):
        radical = node("root", body=linear(2))
        result = compare_rational(frac(atom(1), radical), frac(atom(1), linear(2)))
        self.assertEqual(result["result"], "unknown")

    def test_zero_denominator_is_rejected(self):
        with self.assertRaises(OutsideRational):
            analyze(frac(atom(1), atom(0)))

    def test_two_variables_in_one_tree_are_rejected(self):
        with self.assertRaises(OutsideRational):
            analyze(frac(variable("x"), variable("y")))

    def test_witness_points_to_a_real_denominator_node(self):
        original, reduced = self.reduced_pair()
        result = compare_rational(original, reduced)
        node_id = result["witness"]["node"]
        denominator_ids = {entry["node"] for entry in result["domains"]["left"]["denominators"]}
        self.assertIn(node_id, denominator_ids)


class VariantClassificationTest(unittest.TestCase):
    def test_classify_counts_domain_mismatches_separately(self):
        original = frac(binary("-", variable(), atom(1)),
                        binary("*", linear(1), linear(2)))
        reduced = frac(atom(1), linear(2))
        cards = [
            {"id": "a", "label": "A", "title": "A", "board_revision": 1,
             "board": {"title": "A", "tree": original}},
            {"id": "b", "label": "B", "title": "B", "board_revision": 1,
             "board": {"title": "B", "tree": reduced}},
        ]
        totals, pairs = classify(cards)
        self.assertEqual(totals["domain-different"], 1)
        self.assertEqual(totals["equivalent"], 0)
        self.assertEqual(pairs[0]["result"], "domain-different")
        self.assertEqual(pairs[0]["witness"]["value"], "1")
        self.assertTrue(pairs[0]["domains"]["left"]["denominators"])


if __name__ == "__main__":
    unittest.main()
