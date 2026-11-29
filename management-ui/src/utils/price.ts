/**
 * How the parts of a price per kWh add up, the same rules as the cloud API (pricing.py).
 *
 *   total = (net + energy tax) * (1 + VAT / 100)
 *   net   = total / (1 + VAT / 100) - energy tax
 *
 * The net price is the price excluding energy tax and VAT, so the price types can be compared like for like.
 */

export interface PriceComponents {
  /** Supplier margin, EUR per kWh, excluding VAT. */
  markup_eur_kwh: number;
  /** Energy tax, EUR per kWh, excluding VAT. */
  energy_tax_eur_kwh: number;
  vat_percent: number;
}

/** The price including energy tax and VAT, from the net price. */
export const totalPriceEurKwh = (netEurKwh: number, energyTaxEurKwh: number, vatPercent: number): number =>
  (netEurKwh + energyTaxEurKwh) * (1 + vatPercent / 100);

/** The price excluding energy tax and VAT, from the total price. */
export const netPriceEurKwh = (totalEurKwh: number, energyTaxEurKwh: number, vatPercent: number): number =>
  totalEurKwh / (1 + vatPercent / 100) - energyTaxEurKwh;

/** The VAT in the total price. */
export const vatEurKwh = (totalEurKwh: number, vatPercent: number): number =>
  totalEurKwh - totalEurKwh / (1 + vatPercent / 100);

/** What a kWh of day-ahead energy really costs: the market price (EUR/MWh) plus the markup is the net price,
 *  then the energy tax and the VAT over both. */
export const allInPriceEurKwh = (marketEurMwh: number, components: PriceComponents): number =>
  totalPriceEurKwh(marketEurMwh / 1000 + components.markup_eur_kwh, components.energy_tax_eur_kwh, components.vat_percent);
