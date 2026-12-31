type ContinueGateProps = {
  id: string;
  lead: string;
  reasons: readonly string[];
  visible: boolean;
};

/** Explains why the step Continue action is not available yet. */
export function ContinueGate({ id, lead, reasons, visible }: ContinueGateProps) {
  if (!visible || reasons.length === 0) {
    return null;
  }

  return (
    <div
      id={id}
      role="status"
      data-testid="onboarding-continue-gate"
      className="rounded border border-border bg-bg-2 px-3 py-2 text-sm text-text-2"
    >
      <p className="m-0 font-medium text-text">{lead}</p>
      <ul className="m-0 mt-1 list-disc ps-5">
        {reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
    </div>
  );
}
