"""Pilot rules for hand refunds on cash orders, in one place (King, 16 Dec 2026).

Change these after the pilot instead of hunting through the return, ledger and admin code.
"""

from __future__ import annotations

# (The delivery fee a buyer actually paid is refunded on shop-fault returns by the refund
# composition in app/services/refunds/math.py; change of mind is always item only.)

# Shop's fault on an order whose free delivery the shop funded: give the shop back that
# delivery charge, so it pays K0 for delivery. Convergeo absorbs it (pilot rule).
SHOP_FAULT_REVERSES_SHOP_FUNDED_DELIVERY = True
