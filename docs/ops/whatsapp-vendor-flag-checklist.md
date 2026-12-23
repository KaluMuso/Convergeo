# Before any WhatsApp vendor flag goes on

Applies to `wa_vendor_menu`, `wa_vendor_add_product`, `wa_vendor_shop` and
`wa_vendor_stock`.

- [ ] The API build that keeps outbox dedupe keys out of log lines is merged **and
      deployed** to that environment. A chat reply's key holds the inbound message id,
      which encodes the sender's phone number.
