# WhatsApp joining form

Keep `wa_join_form` off until the owner has checked the draft. With the existing
`wa_join_info` switch on, JOIN shows the usual list whenever the form switch
is missing or off, or the API has no usable form ID.

## Upload and preview

1. Download [the JSON file](../../services/api/app/data/whatsapp_join_form.json) from the reviewed branch. Use the raw file.
2. Open WhatsApp Manager in Meta Business Suite. Select the business account that owns the Convergeo number, then open **Account tools → Flows**.
3. Choose **Create flow**. Give it a unique name such as **Convergeo Join v1**, select **Sign up**, and start with a blank form without an endpoint.
4. In the JSON editor, upload the file or replace the whole example with the file contents. Save the draft. Check that the editor shows version 7.3 and no validation errors.
5. Open **Preview**. Try each of the five business types. Pick an offer and town, including Other. Go back, change a choice and check that the summary updates. There should be no typing or uploads.
6. Check the ID photo warning and the bookings notice for Services and Events only. Check that exactly one Register link appears for each type. It should open `https://vendor.vergeo5.com/en/signup?type=<type>&src=whatsapp-form` with `shop`, `services`, `events`, `wholesale` or `delivery`. If links are rejected or shown as plain text, keep the draft unpublished and have the links removed before repeating preview.
7. Tap **Finish** to close the form. Preview alone does not test the chat reply.

## Publish when approved

1. Once approved, select **Publish** and confirm. Copy the **Flow ID** from the published Flow details.
2. Have the API operator set `WHATSAPP_JOIN_FLOW_ID` to that number and restart the API. Keep the existing allowed-number list. Enable `wa_join_form` with `wa_join_info` on.
3. From an allowed test number, send JOIN. Opening the form should send no Register reply. Finish once and check for one Register button. The invitation expires after 24 hours. Send JOIN again for a fresh one. Each invitation and completion counts toward the existing five replies per day.
4. To return to the list, turn off `wa_join_form`. Old completions are ignored while off. The API saves no form answers.

## When bookings open

The chat reply reads `services_live` and `events_live`. The form has no endpoint and cannot read either switch. Before each launch, prepare a new copy of the JSON and remove “Bookings are not open yet” only from the opening type’s summary case. Update the matching test. Published forms cannot be edited in place. Switch back to the list during the change, preview and publish the new version, replace the API Flow ID and restart before enabling the form again. Invitations for the previous ID will no longer work.
