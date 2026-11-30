import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dmn_operational_bridge.ledger import Account, corporate_actions, mark_to_close, rebalance


class LedgerTests(unittest.TestCase):
    def test_new_target_only_participates_after_next_open(self):
        account = Account(cash=100.0)
        # A decision made at prior close cannot earn the prior close-to-open move.
        result = rebalance(account, 1.0, open_price=110.0, cost_rate=0.0, commission=0.0, integer_shares=False)
        nav, exposure = mark_to_close(account, close_price=121.0)
        self.assertAlmostEqual(result["nav_before_open_trade"], 100.0)
        self.assertAlmostEqual(nav, 110.0)  # Earns open-to-close only: 110 -> 121.
        self.assertAlmostEqual(exposure, 1.0)

    def test_cash_never_negative_at_full_target(self):
        account = Account(cash=100.0)
        rebalance(account, 1.0, open_price=100.0, cost_rate=.0005, commission=0.0, integer_shares=False)
        self.assertGreaterEqual(account.cash, 0.0)
        self.assertLess(account.shares, 1.0)

    def test_integer_rounding_and_dividend_credit(self):
        account = Account(cash=1000.0)
        rebalance(account, .55, open_price=101.0, cost_rate=0.0, commission=0.0, integer_shares=True)
        self.assertEqual(account.shares, 5.0)
        event = corporate_actions(account, split_coefficient=1.0, dividend_amount=.40)
        self.assertAlmostEqual(event["dividend_cash"], 2.0)
        self.assertAlmostEqual(account.cash, 497.0)

    def test_split_applies_to_overnight_position_before_open(self):
        account = Account(cash=0.0, shares=10.0)
        corporate_actions(account, split_coefficient=2.0, dividend_amount=0.0)
        self.assertEqual(account.shares, 20.0)


if __name__ == "__main__":
    unittest.main()
