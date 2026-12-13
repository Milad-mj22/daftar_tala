from decimal import Decimal as D
from django.test import SimpleTestCase
from .calculations import Charge, convert_weight, grams_from, price_line, rounded, weight_in


class CalculationTests(SimpleTestCase):
    def test_purity_and_units(self):
        source = D("100")
        equivalent = convert_weight(source, 750, 752)
        self.assertEqual(equivalent, D("99.734042553191"))
        self.assertAlmostEqual(equivalent * 752, source * 750, places=8)
        self.assertEqual(grams_from(D("1.5"), D("4.608")), D("6.912"))
        self.assertEqual(grams_from(D("30"), D(".001")), D(".030"))
        self.assertEqual(weight_in(D("6.912"), D("4.608")), D("1.5"))

    def test_order_and_charge_bases(self):
        charges = [Charge("running", D("10"), 1, 3), Charge("weight", D("20"), 1, 1),
                   Charge("pure", D("10"), 1, 2), Charge("fixed", D("15"), -1, 4)]
        self.assertEqual(price_line(D("2"), 750, D("100"), charges, 0, "half_up"),
                         (D(200), [D(40), D(15), D(26), D(-15)], D(266)))
        self.assertEqual(rounded(D("2.5"), 0), D(3))
        self.assertEqual(rounded(D("2.5"), 0, "half_even"), D(2))
        self.assertEqual(rounded(D("-2.9"), 0, "down"), D(-2))

