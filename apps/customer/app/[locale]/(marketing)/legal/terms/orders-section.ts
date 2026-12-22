/** Cash-on-delivery sentence stays off the Terms page unless pay_at_door is on. */
export function ordersSectionBody(body: string, codNote: string, payAtDoor: boolean): string {
  if (!payAtDoor) {
    return body;
  }
  const note = codNote.trim();
  return note.length > 0 ? `${body} ${note}` : body;
}
