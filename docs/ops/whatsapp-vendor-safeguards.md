# Vendor commands over WhatsApp: safeguards

All vendor lanes are behind feature flags that default to off. These rules sit in front of them.

| Rule               | Behaviour                                                                                                                                                     |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Admin-bound number | Only a number an admin bound to the shop can send commands. It must be the owner's verified phone. It is revoked when that phone or the shop's owner changes. |
| Stale guard        | A message Meta sent more than 10 minutes ago, or with no send time, is ignored. STOP and START are handled before this and still work.                        |
| Rate limit         | 30 vendor messages per phone in 10 minutes. Extra messages get no reply.                                                                                      |
| Confirm step       | A change is held until the vendor replies `YES <code>` within 5 minutes. A code works once.                                                                   |
| Reply dedupe       | One reply per inbound message. The key never holds a phone number or message text.                                                                            |

## Bind a number (admin API, no screen yet)

Needs the `vendors.manage` permission. Every change is written to the audit log with the last four digits only.

```
GET    /admin/vendors/{vendor_id}/whatsapp-number
PUT    /admin/vendors/{vendor_id}/whatsapp-number   {"phone": "+260XXXXXXXXX"}
DELETE /admin/vendors/{vendor_id}/whatsapp-number
```

A `422` means the number is not the owner's verified phone. A `409` means another shop holds it.
