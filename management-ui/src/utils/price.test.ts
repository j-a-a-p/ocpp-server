import { describe, expect, it } from "vitest";
import { allInPriceEurKwh, netPriceEurKwh, totalPriceEurKwh, vatEurKwh } from "./price";

const noComponents = { markup_eur_kwh: 0, energy_tax_eur_kwh: 0, vat_percent: 21 };

describe("allInPriceEurKwh", () => {
  it("adds the markup to the market price, then the energy tax, and the VAT over both", () => {
    // 150 EUR/MWh is 0.15 EUR/kWh; plus the markup 0.02 is 0.17 net, plus energy tax 0.10, 21% VAT over 0.27.
    const price = allInPriceEurKwh(150, { markup_eur_kwh: 0.02, energy_tax_eur_kwh: 0.1, vat_percent: 21 });

    expect(price).toBeCloseTo(0.3267, 10);
  });

  it("adds only the VAT when there are no components", () => {
    expect(allInPriceEurKwh(100, noComponents)).toBeCloseTo(0.121, 10);
  });

  it("still adds the energy tax to a negative market price", () => {
    expect(allInPriceEurKwh(-50, { ...noComponents, energy_tax_eur_kwh: 0.1, vat_percent: 0 })).toBeCloseTo(0.05, 10);
  });
});

describe("net, total and VAT", () => {
  it("charges the VAT over the net price plus the energy tax", () => {
    expect(totalPriceEurKwh(0.2, 0.1, 21)).toBeCloseTo(0.363, 10);
  });

  it("takes both taxes off the total to get the net price", () => {
    expect(netPriceEurKwh(0.363, 0.1, 21)).toBeCloseTo(0.2, 10);
  });

  it("makes the net price of a price without energy tax the price without VAT", () => {
    expect(netPriceEurKwh(0.3, 0, 21)).toBeCloseTo(0.3 / 1.21, 10);
  });

  it("splits the total into net price, energy tax and VAT", () => {
    const total = totalPriceEurKwh(0.2, 0.1, 21);

    expect(vatEurKwh(total, 21)).toBeCloseTo(0.063, 10);
    expect(netPriceEurKwh(total, 0.1, 21) + 0.1 + vatEurKwh(total, 21)).toBeCloseTo(total, 10);
  });
});
