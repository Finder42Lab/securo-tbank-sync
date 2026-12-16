from decimal import Decimal

from securo_tbank.mapping import decimal_value, is_trade
from securo_tbank.payload import build, number


def test_decimal_value_reads_units_and_nano():
    assert decimal_value({"units": "12", "nano": 340_000_000}) == Decimal("12.34")
    assert decimal_value({"units": "-12", "nano": -340_000_000}) == Decimal("-12.34")
    assert number(Decimal("1.123456789")) == "1.12345679"


def test_all_buy_sell_variants_are_trades():
    trade_types = {
        "OPERATION_TYPE_BUY",
        "OPERATION_TYPE_BUY_CARD",
        "OPERATION_TYPE_BUY_MARGIN",
        "OPERATION_TYPE_DELIVERY_BUY",
        "OPERATION_TYPE_PRIMARY_ORDER",
        "OPERATION_TYPE_SELL",
        "OPERATION_TYPE_SELL_CARD",
        "OPERATION_TYPE_SELL_MARGIN",
        "OPERATION_TYPE_DELIVERY_SELL",
    }
    assert all(is_trade({"type": item}) for item in trade_types)
    assert not is_trade({"type": "OPERATION_TYPE_DIVIDEND"})


def test_builds_cash_transactions_holding_and_trade():
    accounts = [{"id": "2000000001", "name": "ИИС"}]
    positions = {
        "2000000001": {
            "money": [{"currency": "rub", "units": "1000", "nano": 0}]
        }
    }
    portfolios = {
        "2000000001": {
            "positions": [
                {
                    "instrumentUid": "uid-1",
                    "figi": "BBG000",
                    "instrumentType": "share",
                    "quantity": {"units": "2", "nano": 0},
                    "currentPrice": {"currency": "rub", "units": "150", "nano": 0},
                    "currentNkd": {"currency": "rub", "units": "5", "nano": 0},
                    "averagePositionPriceFifo": {
                        "currency": "rub",
                        "units": "100",
                        "nano": 0,
                    },
                }
            ]
        }
    }
    operations = {
        "2000000001": [
            {
                "id": "div-1",
                "type": "OPERATION_TYPE_DIVIDEND",
                "description": "Дивиденды",
                "date": "2026-01-02T10:00:00Z",
                "payment": {"currency": "rub", "units": "10", "nano": 0},
            },
            {
                "id": "buy-1",
                "type": "OPERATION_TYPE_BUY",
                "date": "2026-01-01T10:00:00Z",
                "instrumentUid": "uid-1",
                "quantity": "2",
                "price": {"currency": "rub", "units": "100", "nano": 0},
                "payment": {"currency": "rub", "units": "-200", "nano": 0},
                "commission": {"currency": "rub", "units": "-1", "nano": 0},
                "tradesInfo": {
                    "trades": [
                        {
                            "num": "execution-1",
                            "date": "2026-01-01T10:00:01Z",
                            "quantity": "2",
                            "price": {
                                "currency": "rub",
                                "units": "100",
                                "nano": 0,
                            },
                        }
                    ]
                },
            },
        ]
    }
    instruments = {
        "uid-1": {
            "name": "Пример",
            "ticker": "EXMP",
            "isin": "RU0000000001",
            "instrumentType": "share",
        }
    }

    data = build(accounts, positions, portfolios, operations, instruments)

    assert data["contract"] == 1
    account = data["accounts"][0]
    assert account["external_id"] == "tbank:2000000001:RUB"
    assert account["balance"] == "1000"
    assert account["transactions"][0]["amount"] == "10"
    holding = data["holdings"][0]
    assert holding["external_id"] == "tbank:2000000001:uid-1"
    assert holding["account_external_id"] == "tbank:2000000001"
    assert holding["account_name"] == "ИИС"
    assert holding["current_value"] == "310"
    assert holding["trades"][0] == {
        "external_id": "tbank:2000000001:trade:buy-1:execution-1",
        "kind": "buy",
        "date": "2026-01-01",
        "quantity": "2",
        "price": "100",
        "fee": "1",
    }


def test_does_not_import_currency_position_as_holding():
    account_id = "2000000001"
    data = build(
        [{"id": account_id, "name": "Брокерский"}],
        {
            account_id: {
                "money": [{"currency": "rub", "units": "1000", "nano": 0}],
            }
        },
        {
            account_id: {
                "positions": [
                    {
                        "instrumentUid": "RUB000UTSTOM",
                        "figi": "RUB000UTSTOM",
                        "instrumentType": "currency",
                        "quantity": {"units": "1000", "nano": 0},
                        "currentPrice": {
                            "currency": "rub",
                            "units": "1",
                            "nano": 0,
                        },
                    }
                ]
            }
        },
        {account_id: []},
        {
            "RUB000UTSTOM": {
                "instrumentType": "currency",
                "ticker": "RUB",
            }
        },
    )

    assert len(data["accounts"]) == 1
    assert data["accounts"][0]["balance"] == "1000"
    assert data["holdings"] == []


def test_wallets_follow_brokerage_accounts_not_currencies_or_names():
    accounts = [
        {"id": "brokerage", "name": "Мой счёт"},
        {"id": "iis", "name": "Мой счёт"},
    ]
    positions = {
        account["id"]: {
            "money": [
                {"currency": "rub", "units": "100"},
                {"currency": "usd", "units": "10"},
            ]
        }
        for account in accounts
    }
    portfolios = {
        account["id"]: {
            "positions": [
                {
                    "instrumentUid": f"uid-{currency}",
                    "instrumentType": "share",
                    "quantity": {"units": "1"},
                    "currentPrice": {"currency": currency, "units": "10"},
                }
                for currency in ("rub", "usd")
            ]
        }
        for account in accounts
    }

    data = build(accounts, positions, portfolios, {}, {})

    assert len(data["accounts"]) == 4
    assert [holding["account_external_id"] for holding in data["holdings"]] == [
        "tbank:brokerage", "tbank:brokerage", "tbank:iis", "tbank:iis",
    ]
    assert all(holding["account_name"] == "Мой счёт" for holding in data["holdings"])
    assert len({holding["external_id"] for holding in data["holdings"]}) == 4


def test_wallet_name_fallback_and_length_limit():
    for brokerage, expected in [
        ({"id": "2000000001"}, "T-Bank 0001"),
        ({"id": "2000000001", "name": "Я" * 300}, "Я" * 255),
    ]:
        data = build(
            [brokerage], {},
            {"2000000001": {"positions": [{"instrumentUid": "uid-1"}]}},
            {}, {},
        )
        assert data["holdings"][0]["account_name"] == expected
