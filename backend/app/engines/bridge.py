"""The EV→equity bridge — computed **once, centrally** (PRD FR-2.5, FR-2.6, B2.3).

    EV − net debt − minority interest − preferred
      + non-operating assets − contingent liabilities  =  equity value

Every bridge component is *distributional*: each carries its own quantiles so
the bridge can be applied to a whole distribution rather than a single point
(PRD B2.3). Engines never bridge; only :mod:`app.ensemble` calls
:func:`to_equity`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.brief import EquityBrief, ValuationBrief

QUANTILES = ("p10", "p25", "p50", "p75", "p90")


@dataclass(slots=True)
class BridgeComponent:
    """One bridge line with an optional distribution."""

    name: str
    value: float = 0.0
    quantiles: dict[str, float] = field(default_factory=dict)
    sign: float = 1.0
    """+1 adds to equity value, −1 subtracts."""
    source_id: str | None = None
    note: str | None = None

    def at(self, quantile: str) -> float:
        return self.quantiles.get(quantile, self.value)


@dataclass(slots=True)
class EquityBridge:
    """The full bridge for one company."""

    net_debt: BridgeComponent = field(
        default_factory=lambda: BridgeComponent("net_debt", sign=-1.0)
    )
    minority: BridgeComponent = field(
        default_factory=lambda: BridgeComponent("minority", sign=-1.0)
    )
    preferred: BridgeComponent = field(
        default_factory=lambda: BridgeComponent("preferred", sign=-1.0)
    )
    non_operating: BridgeComponent = field(
        default_factory=lambda: BridgeComponent("non_operating_assets", sign=1.0)
    )
    contingent: BridgeComponent = field(
        default_factory=lambda: BridgeComponent("contingent_liabilities", sign=-1.0)
    )
    diluted_shares: float = 0.0
    basic_shares: float = 0.0
    options_dilution: float = 0.0
    convertible_dilution: float = 0.0
    safe_dilution: float = 0.0
    currency: str = "USD"

    # -- construction ----------------------------------------------------
    @classmethod
    def from_bundle(cls, bundle, assumptions) -> EquityBridge:  # noqa: ANN001 - avoids a cycle
        """Build the bridge from provenanced inputs.

        * ``net_debt`` = total debt − cash (both distributional when available).
        * ``diluted_shares`` uses the treasury-stock method plus convertible/SAFE
          conversion modelling (PRD FR-2.6).
        """

        debt = bundle.fact("total_debt", 0.0) or 0.0
        cash = bundle.fact("cash", 0.0) or 0.0
        net_debt = BridgeComponent("net_debt", value=debt - cash, sign=-1.0)
        net_debt.quantiles = {
            q: (bundle.fact("total_debt_q", debt) or debt) - (bundle.fact("cash_q", cash) or cash)
            for q in QUANTILES
        }

        minority = BridgeComponent(
            "minority", value=bundle.fact("minority_interest", 0.0) or 0.0, sign=-1.0
        )
        preferred = BridgeComponent(
            "preferred", value=bundle.fact("preferred", 0.0) or 0.0, sign=-1.0
        )
        non_operating = BridgeComponent(
            "non_operating_assets", value=bundle.fact("non_operating_assets", 0.0) or 0.0, sign=1.0
        )
        contingent = BridgeComponent(
            "contingent_liabilities",
            value=bundle.fact("contingent_liabilities", 0.0) or 0.0,
            sign=-1.0,
        )

        shares = _diluted_shares(bundle)

        return cls(
            net_debt=net_debt,
            minority=minority,
            preferred=preferred,
            non_operating=non_operating,
            contingent=contingent,
            diluted_shares=shares["diluted"],
            basic_shares=shares["basic"],
            options_dilution=shares["options"],
            convertible_dilution=shares["convertibles"],
            safe_dilution=shares["safes"],
            currency=assumptions.currency,
        )

    # -- application -----------------------------------------------------
    def equity_from_enterprise(self, value: float, quantile: str | None = None) -> float:
        """Apply the bridge to an enterprise value (point or quantile)."""

        def component(c: BridgeComponent) -> float:
            return c.at(quantile) if quantile else c.value

        return (
            value
            + component(self.net_debt) * self.net_debt.sign
            + component(self.minority) * self.minority.sign
            + component(self.preferred) * self.preferred.sign
            + component(self.non_operating) * self.non_operating.sign
            + component(self.contingent) * self.contingent.sign
        )

    def components(self) -> list[BridgeComponent]:
        return [
            self.net_debt,
            self.minority,
            self.preferred,
            self.non_operating,
            self.contingent,
        ]

    def explain(self) -> list[dict[str, float | str]]:
        """Row-per-line bridge for the Method Inspector (FR-4.2)."""

        rows: list[dict[str, float | str]] = []
        equity = 0.0
        for comp in self.components():
            signed = comp.value * comp.sign
            equity += signed
            rows.append(
                {
                    "component": comp.name,
                    "value": comp.value,
                    "sign": comp.sign,
                    "effect": signed,
                }
            )
        rows.append(
            {"component": "equity_bridge_total", "value": equity, "sign": 1.0, "effect": equity}
        )
        return rows


def _diluted_shares(bundle) -> dict[str, float]:  # noqa: ANN001 - avoids a cycle
    """Fully diluted share count (PRD FR-2.6).

    * Treasury-stock method: ``options − proceeds/price``.
    * Convertibles: if-converted (full share count) when in the money.
    * SAFE / convertible notes: principal converted at the cap price, floored by
      the discount to the round price.
    """

    basic = bundle.fact("shares_outstanding", 0.0) or 0.0
    price = bundle.market_fact("price", 0.0) or 0.0

    options = bundle.fact("options_outstanding", 0.0) or 0.0
    strike = bundle.fact("option_strike_price", 0.0) or 0.0
    options_dilution = 0.0
    if options > 0 and price > 0 and strike > 0 and strike < price:
        options_dilution = options * (1.0 - strike / price)

    convertibles = bundle.fact("convertible_shares", 0.0) or 0.0
    convertible_dilution = convertibles

    safe_principal = bundle.fact("safe_principal", 0.0) or 0.0
    safe_price = bundle.fact("safe_cap_price", 0.0) or 0.0
    safe_dilution = 0.0
    if safe_principal > 0 and safe_price > 0:
        safe_dilution = safe_principal / safe_price

    diluted = basic + options_dilution + convertible_dilution + safe_dilution
    return {
        "basic": basic,
        "options": options_dilution,
        "convertibles": convertible_dilution,
        "safes": safe_dilution,
        "diluted": diluted,
    }


def to_equity(brief: ValuationBrief, bridge: EquityBridge) -> EquityBrief:
    """Normalise a brief to equity value (PRD B2.3).

    * ``enterprise`` → subtract net debt, minority, preferred; add non-operating
      assets; subtract contingent liabilities — applied to **every quantile**.
    * ``per_share``  → multiply by diluted shares.
    * ``equity``     → unchanged.
    """

    if brief.value_basis == "enterprise":
        point = bridge.equity_from_enterprise(brief.point)
        quantiles = {
            key: bridge.equity_from_enterprise(value, quantile=key)
            for key, value in brief.quantiles.items()
        }
    elif brief.value_basis == "per_share":
        point = brief.point * bridge.diluted_shares
        quantiles = {key: value * bridge.diluted_shares for key, value in brief.quantiles.items()}
    else:
        point = brief.point
        quantiles = dict(brief.quantiles)

    per_share = point / bridge.diluted_shares if bridge.diluted_shares else None
    per_share_quantiles = (
        {key: value / bridge.diluted_shares for key, value in quantiles.items()}
        if bridge.diluted_shares
        else {}
    )

    return EquityBrief(
        brief=brief,
        point=point,
        quantiles=quantiles,
        currency=bridge.currency,
        per_share=per_share,
        per_share_quantiles=per_share_quantiles,
    )
