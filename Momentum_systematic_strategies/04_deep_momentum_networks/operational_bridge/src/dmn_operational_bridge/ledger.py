"""Event-driven, long/cash accounting for a next-open replay.

Prices are unadjusted OHLC. Adjusted prices are intentionally absent here.
"""
from dataclasses import dataclass
import math


@dataclass
class Account:
    cash: float
    shares: float = 0.0


def corporate_actions(account: Account, split_coefficient: float, dividend_amount: float) -> dict:
    """Apply a split then credit an ex-date dividend to shares carried overnight.

    Gold provides an ex-date amount but not a payment date. This is an explicit
    replay convention, not a claim about broker settlement timing.
    """
    shares_before = account.shares
    if split_coefficient <= 0:
        raise ValueError("split coefficient must be positive")
    account.shares *= split_coefficient
    dividend_cash = shares_before * dividend_amount
    account.cash += dividend_cash
    return {"split_coefficient": split_coefficient, "dividend_amount": dividend_amount, "dividend_cash": dividend_cash}


def rebalance(account: Account, target_weight: float, open_price: float, cost_rate: float, commission: float, integer_shares: bool) -> dict:
    """Rebalance at the observed open without cash borrowing or short sales."""
    if not 0 <= target_weight <= 1:
        raise ValueError("target weight outside [0, 1]")
    if open_price <= 0:
        raise ValueError("open price must be positive")
    nav_before = account.cash + account.shares * open_price
    raw_desired = target_weight * nav_before / open_price
    desired = math.floor(raw_desired + 1e-12) if integer_shares else raw_desired
    desired = max(0.0, desired)
    requested_delta = desired - account.shares

    # Sell first: sales cannot create a negative share balance.
    if requested_delta < 0:
        filled_delta = max(requested_delta, -account.shares)
    else:
        affordable = max(0.0, (account.cash - commission) / (open_price * (1 + cost_rate)))
        affordable = math.floor(affordable + 1e-12) if integer_shares else affordable
        filled_delta = min(requested_delta, affordable)
    notional = abs(filled_delta) * open_price
    transaction_cost = notional * cost_rate
    order_commission = commission if abs(filled_delta) > 1e-12 else 0.0
    if filled_delta > 0:
        account.cash -= filled_delta * open_price + transaction_cost + order_commission
    elif filled_delta < 0:
        account.cash += abs(filled_delta) * open_price - transaction_cost - order_commission
    account.shares += filled_delta
    if account.cash < -1e-7 or account.shares < -1e-9:
        raise AssertionError("cash or shares became negative")
    account.cash = max(0.0, account.cash)
    account.shares = max(0.0, account.shares)
    return {
        "nav_before_open_trade": nav_before,
        "raw_desired_shares": raw_desired,
        "desired_shares": desired,
        "filled_delta_shares": filled_delta,
        "fill_price": open_price if abs(filled_delta) > 1e-12 else None,
        "trade_notional": notional,
        "transaction_cost": transaction_cost,
        "commission": order_commission,
        "blocked_by_cash": requested_delta > filled_delta + 1e-10,
    }


def mark_to_close(account: Account, close_price: float) -> tuple[float, float]:
    if close_price <= 0:
        raise ValueError("close price must be positive")
    nav = account.cash + account.shares * close_price
    exposure = 0.0 if nav <= 0 else account.shares * close_price / nav
    return nav, exposure
