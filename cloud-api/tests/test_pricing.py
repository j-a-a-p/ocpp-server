"""How a price per kWh adds up: net price, energy tax and VAT make the total."""
import pytest

from pricing import all_in_price_eur_kwh, net_price_eur_kwh, total_price_eur_kwh, vat_eur_kwh


class TestTotalAndNet:
    def test_vat_is_charged_over_the_net_price_plus_the_energy_tax(self):
        # (0.20 + 0.10) * 1.21
        assert total_price_eur_kwh(0.20, 0.10, 21) == pytest.approx(0.363)

    def test_the_net_price_is_the_total_without_both_taxes(self):
        assert net_price_eur_kwh(0.363, 0.10, 21) == pytest.approx(0.20)

    def test_the_net_price_of_a_price_without_energy_tax_is_the_price_without_vat(self):
        assert net_price_eur_kwh(0.30, 0, 21) == pytest.approx(0.30 / 1.21)

    def test_net_and_total_undo_each_other(self):
        total = total_price_eur_kwh(0.1234, 0.0916, 21)

        assert net_price_eur_kwh(total, 0.0916, 21) == pytest.approx(0.1234)

    def test_the_vat_is_the_part_of_the_total_that_is_not_net_plus_energy_tax(self):
        total = total_price_eur_kwh(0.20, 0.10, 21)

        assert vat_eur_kwh(total, 21) == pytest.approx(0.063)
        assert net_price_eur_kwh(total, 0.10, 21) + 0.10 + vat_eur_kwh(total, 21) == pytest.approx(total)

    def test_without_vat_the_total_is_net_plus_energy_tax(self):
        assert total_price_eur_kwh(0.20, 0.10, 0) == pytest.approx(0.30)
        assert vat_eur_kwh(0.30, 0) == 0


class TestAllInPrice:
    def test_market_price_plus_markup_is_the_net_price_then_energy_tax_and_vat(self):
        # 150 EUR/MWh is 0.15 EUR/kWh. Plus the markup 0.02 is 0.17 net, plus energy tax 0.10, 21% VAT on 0.27.
        price = all_in_price_eur_kwh(150, markup_eur_kwh=0.02, energy_tax_eur_kwh=0.10, vat_percent=21)

        assert price == pytest.approx(0.3267)

    def test_without_components_only_the_vat_is_added(self):
        assert all_in_price_eur_kwh(100, 0, 0, 21) == pytest.approx(0.121)

    def test_a_negative_market_price_still_adds_the_energy_tax(self):
        # Negative market prices happen in sunny hours; the energy tax is still paid.
        assert all_in_price_eur_kwh(-50, 0, 0.10, 0) == pytest.approx(0.05)

    def test_the_net_price_of_an_all_in_price_is_market_plus_markup(self):
        total = all_in_price_eur_kwh(150, 0.02, 0.10, 21)

        assert net_price_eur_kwh(total, 0.10, 21) == pytest.approx(0.17)
