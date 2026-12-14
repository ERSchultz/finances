import pytest

from finances import categorize, db

CASES = [
    ("credit", 100, "Payment Thank You-Mobile", "Card Payment"),
    ("credit", 100, "AUTOMATIC PAYMENT - THANK", "Card Payment"),
    ("credit", 100, "CAPITAL ONE AUTOPAY PYMT", "Card Payment"),
    ("checking", -100, "ACH Withdrawal CHASE CREDIT CRD EPAY", "Card Payment"),
    ("checking", -100, "ACH Withdrawal CAPITAL ONE CRCARDPMT", "Card Payment"),
    ("savings", 100, "Online banking Deposit Funds Transfer via Mobile", "Transfer"),
    ("checking", 100, "ACH Deposit EXAMPLE CORP EXPENSE REIMB JANE DOE", "Work Expense"),
    ("checking", 100, "ACH Deposit EXAMPLE CORP PAYROLL", None),
    ("checking", -100, "Check", None),
    # Paybacks and ordinary spending must not be excluded.
    ("checking", 100, "ACH Deposit VENMO CASHOUT", None),
    ("checking", -100, "ACH Withdrawal VENMO PAYMENT", None),
    ("checking", 100, "ACH Deposit EXAMPLE CORP PAYROLL", None),
    ("credit", 100, "HOME DEPOT refund", None),
    ("credit", -100, "NETFLIX AUTOPAY", None),
]


@pytest.mark.parametrize("kind, amount, description, expected", CASES)
def test_transfer_rules(kind, amount, description, expected):
    assert categorize.match(categorize.load_transfer_rules(), kind, amount, description) == expected


def test_user_category_is_never_overridden():
    con = db.connect()
    con.execute("INSERT INTO accounts (id, kind) VALUES ('a', 'credit')")
    for txn_id, category, source in (("mine", "Social", "user"), ("new", None, None)):
        con.execute("INSERT INTO transactions (account_id, id, amount_cents, description, category, "
                    "category_source) VALUES ('a', ?, 100, 'Payment Thank You', ?, ?)",
                    (txn_id, category, source))
    assert categorize.apply(con) == 1
    assert dict(con.execute("SELECT id, category FROM transactions")) == {
        "mine": "Social", "new": "Card Payment"}
