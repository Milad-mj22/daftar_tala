from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from apps.core.money import convert_iranian_currency
from apps.gold.calculations import INVOICE_REFERENCE_PURITY, ZERO, exact_arithmetic, rounded
from apps.invoices.models import ChargeType
from .models import Movement


COST_CURRENCY = "ریال"


@dataclass
class StockCost:
    grams: Decimal = ZERO
    amount: Decimal | None = ZERO

    def receive(self, grams, amount):
        balance = self.grams + grams
        if balance <= ZERO:
            self.amount = ZERO if balance == ZERO else None
        elif self.grams <= ZERO:
            self.amount = amount * balance / grams if amount is not None else None
        elif self.amount is None or amount is None:
            self.amount = None
        else:
            self.amount += amount
        self.grams = balance

    def remove(self, grams, *, original=None, reverse_receipt=False):
        cost = None
        if self.amount is not None and ZERO < grams <= self.grams:
            if not reverse_receipt:
                cost = self.amount if grams == self.grams else self.amount * grams / self.grams
            elif original is not None and original <= self.amount:
                cost = original
        self.grams -= grams
        if self.grams == ZERO:
            self.amount = ZERO
        elif cost is None:
            self.amount = None
        else:
            self.amount -= cost
        return cost


def line_amount(line, invoice, *, sale):
    if invoice.gold_purity:
        if not line.gram_price:
            return None
        # A gold obligation records the weight owed, including fees at 752 fineness.
        grams = line.grams + line.gold_fees_752 * INVOICE_REFERENCE_PURITY / line.purity
        return rounded(max(ZERO, grams) * line.gram_price, invoice.scale, invoice.rounding)
    if sale:
        return line.total - sum((charge.total for charge in line.charges.all()
                                 if charge.category == ChargeType.Category.TAX), ZERO)
    return line.total


def receipt_cost(movement):
    if movement.kind == Movement.Kind.INVOICE and movement.invoice_line_id:
        invoice = movement.invoice
        amount = line_amount(movement.invoice_line, invoice, sale=False)
        return convert_iranian_currency(amount, invoice.currency, COST_CURRENCY)
    if movement.kind == Movement.Kind.SETTLEMENT and movement.settlement_id:
        settlement = movement.settlement
        return convert_iranian_currency(settlement.cash_value, settlement.currency, COST_CURRENCY)
    return convert_iranian_currency(movement.cost_amount, movement.cost_currency, COST_CURRENCY)


@exact_arithmetic
def inventory_costs(year, through=None):
    movements = year.scope(Movement.objects.select_related("invoice", "invoice_line", "settlement")
                           .prefetch_related("invoice_line__charges").order_by("date", "pk"))
    if through is not None:
        movements = movements.filter(date__lte=through)
    stock = defaultdict(StockCost)
    original_costs, conversion_costs, sale_costs = {}, {}, {}
    for movement in movements:
        grams = movement.grams
        if not grams:
            continue
        pool = stock[movement.purity]
        reversal = movement.kind == Movement.Kind.REVERSAL
        original = original_costs.get(movement.reversal_of_id)
        if grams > ZERO:
            if reversal:
                cost = original
            elif movement.kind == Movement.Kind.CONVERSION:
                cost = conversion_costs.get(movement.conversion_id)
            else:
                cost = receipt_cost(movement)
            pool.receive(grams, cost)
        else:
            cost = pool.remove(-grams, original=original, reverse_receipt=reversal)
            if movement.kind == Movement.Kind.CONVERSION:
                conversion_costs[movement.conversion_id] = cost
            if movement.kind == Movement.Kind.INVOICE and movement.invoice_line_id:
                sale_costs[movement.invoice_line_id] = cost
        original_costs[movement.pk] = cost
    return stock, sale_costs


@dataclass(frozen=True)
class GrossAmounts:
    revenue: Decimal | None
    cost: Decimal | None

    @property
    @exact_arithmetic
    def profit(self):
        return self.revenue - self.cost if self.revenue is not None and self.cost is not None else None


@exact_arithmetic
def sale_profit(invoice, lines, costs):
    rows = []
    accumulated_cost = allocated_cost = ZERO
    for line in lines:
        revenue = line_amount(line, invoice, sale=True)
        cost = convert_iranian_currency(costs.get(line.pk), COST_CURRENCY, invoice.currency)
        if cost is not None:
            # Allocate each rounded increment so the lines add up to the rounded invoice cost.
            accumulated_cost += cost
            rounded_total = rounded(accumulated_cost, invoice.scale, invoice.rounding)
            cost = rounded_total - allocated_cost
            allocated_cost = rounded_total
        rows.append((line, GrossAmounts(revenue, cost)))
    amounts = [result for _, result in rows]
    revenue = sum((result.revenue for result in amounts), ZERO) if all(
        result.revenue is not None for result in amounts
    ) else None
    cost = allocated_cost if all(result.cost is not None for result in amounts) else None
    return GrossAmounts(revenue, cost), rows
