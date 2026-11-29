"""How the parts of a price per kWh add up. Pure calculations, no database.

Every price type (normaal, dal, day ahead 15 min) is described by the same three numbers:

    total   what the customer pays per kWh, including energy tax and VAT
    energy tax   the energy tax in it, per kWh, excluding VAT
    vat percent  the VAT percentage, over the net price plus the energy tax

and the net price follows from them. It is the price excluding both taxes, so prices of different types can be
compared like for like:

    total = (net + energy tax) * (1 + vat / 100)
    net   = total / (1 + vat / 100) - energy tax
"""
EUR_PER_MWH_TO_EUR_PER_KWH = 1 / 1000
DEFAULT_VAT_PERCENT = 21.0  # the Dutch VAT on electricity


def total_price_eur_kwh(net_eur_kwh: float, energy_tax_eur_kwh: float, vat_percent: float) -> float:
    """The price including energy tax and VAT, from the net price."""
    return (net_eur_kwh + energy_tax_eur_kwh) * (1 + vat_percent / 100)


def net_price_eur_kwh(total_eur_kwh: float, energy_tax_eur_kwh: float, vat_percent: float) -> float:
    """The price excluding energy tax and VAT, from the total price."""
    return total_eur_kwh / (1 + vat_percent / 100) - energy_tax_eur_kwh


def vat_eur_kwh(total_eur_kwh: float, vat_percent: float) -> float:
    """The VAT in the total price."""
    return total_eur_kwh - total_eur_kwh / (1 + vat_percent / 100)


def all_in_price_eur_kwh(
    market_eur_mwh: float,
    markup_eur_kwh: float,
    energy_tax_eur_kwh: float,
    vat_percent: float,
) -> float:
    """What a kWh of day-ahead energy really costs: the market price plus the markup is the net price, then the
    energy tax and the VAT over both.

    The market price is in EUR/MWh. The markup and the energy tax are in EUR/kWh and exclude VAT.
    """
    net = market_eur_mwh * EUR_PER_MWH_TO_EUR_PER_KWH + markup_eur_kwh
    return total_price_eur_kwh(net, energy_tax_eur_kwh, vat_percent)
