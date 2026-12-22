import unittest
from uuid import uuid4

from simulator.app import Transfer, investigate


class LabPolicyTests(unittest.TestCase):
    def test_threshold_and_signal_combinations(self):
        for amount, first, device, expected in [
            (1000, True, "new", None), (1001, False, "known", 3),
            (1500, True, "known", 6), (1500, True, "new", 8),
            (3000, False, "new", 7), (3000, True, "new", 10),
        ]:
            with self.subTest(amount=amount, expected=expected):
                tx = Transfer(request=uuid4(), dollars=amount, payee="new", device=device)
                self.assertEqual(investigate(tx, first)[0], expected)

    def test_invalid_input(self):
        for amount in [0, -1, 1.5, True, 10001]:
            with self.assertRaises(ValueError):
                Transfer(request=uuid4(), dollars=amount, payee="new", device="known")
