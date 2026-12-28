"""Return and dispute status sets that both the return and the dispute code need.

This module imports nothing, so the return code and the dispute code can share it without
importing each other.
"""

from __future__ import annotations

#: A return in any of these states already owns the item's refund (a rejected one does not).
LIVE_RETURN_STATUSES = ("requested", "approved", "awaiting_hand_refund", "completed")

#: A dispute that ended in one of these paid, or may still pay, a refund for its order, so an
#: item it was about cannot also be refunded by a return. A dispute that ended with the money
#: released to the shop, or that was rejected, paid nothing and no longer blocks.
DISPUTE_ENDED_WITHOUT_REFUND = ("resolved_release", "rejected")

#: A full refund covers the whole order, so after one no item of the order can be returned.
DISPUTE_FULL_REFUND = ("resolved_refund",)
