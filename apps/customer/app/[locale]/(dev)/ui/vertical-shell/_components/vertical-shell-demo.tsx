"use client";
/* eslint-disable @vergeo/no-hardcoded-strings -- dev-only vertical shell harness */

import { primaryAction } from "@vergeo/ui/src/primary-action";
import { BaseCard } from "@vergeo/ui/src/vertical-base-card";
import { VerticalShell } from "@vergeo/ui/src/vertical-shell";
import { VerticalStickyActionBar } from "@vergeo/ui/src/vertical-sticky-action-bar";
import { useMemo, useState } from "react";

import type { CommerceVertical } from "@vergeo/ui/src/primary-action";

type ScenarioId =
  | "products"
  | "services"
  | "events"
  | "suppliesVerified"
  | "suppliesLocked"
  | "suppliesMoq"
  | "unknownArchetype"
  | "flagOff";

type Scenario = {
  id: ScenarioId;
  label: string;
  vertical: CommerceVertical;
  archetype: string;
  flagsOn: boolean;
  verifiedBuyer: boolean;
  quantity: number;
  moq?: number;
  priceNgwee: number;
};

export type VerticalShellDemoLabels = {
  shell: {
    demoTitle: string;
    demoLead: string;
    scenarioLabel: string;
    priceAria: string;
  };
  primaryAction: Record<string, string>;
  demo: Record<ScenarioId, string>;
};

type Props = {
  labels: VerticalShellDemoLabels;
};

const SCENARIOS: Omit<Scenario, "label">[] = [
  {
    id: "products",
    vertical: "products",
    archetype: "buy_now",
    flagsOn: true,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 89_900,
  },
  {
    id: "services",
    vertical: "services",
    archetype: "bookable",
    flagsOn: true,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 35_000,
  },
  {
    id: "events",
    vertical: "events",
    archetype: "event_ticket",
    flagsOn: true,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 15_000,
  },
  {
    id: "suppliesVerified",
    vertical: "supplies",
    archetype: "wholesale_tier",
    flagsOn: true,
    verifiedBuyer: true,
    quantity: 24,
    moq: 10,
    priceNgwee: 420_000,
  },
  {
    id: "suppliesLocked",
    vertical: "supplies",
    archetype: "wholesale_tier",
    flagsOn: true,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 0,
  },
  {
    id: "suppliesMoq",
    vertical: "supplies",
    archetype: "wholesale_tier",
    flagsOn: true,
    verifiedBuyer: true,
    quantity: 3,
    moq: 10,
    priceNgwee: 175_000,
  },
  {
    id: "unknownArchetype",
    vertical: "directory",
    archetype: "custom-thing",
    flagsOn: true,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 0,
  },
  {
    id: "flagOff",
    vertical: "products",
    archetype: "buy_now",
    flagsOn: false,
    verifiedBuyer: false,
    quantity: 1,
    priceNgwee: 10_000,
  },
];

function resolveLabel(labels: VerticalShellDemoLabels, key: string): string {
  const path = key.split(".");
  if (path[0] === "primaryAction" && path[1]) {
    return labels.primaryAction[path[1]] ?? key;
  }
  return key;
}

export function VerticalShellDemo({ labels }: Props) {
  const scenarios = useMemo(
    () =>
      SCENARIOS.map((row) => ({
        ...row,
        label: labels.demo[row.id],
      })),
    [labels],
  );
  const [scenarioId, setScenarioId] = useState<ScenarioId>("products");
  const scenario = scenarios.find((s) => s.id === scenarioId) ?? scenarios[0]!;

  const action = primaryAction(
    scenario.vertical,
    scenario.archetype,
    { verticalExperiencesV1: scenario.flagsOn },
    { verifiedBuyer: scenario.verifiedBuyer, quantity: scenario.quantity },
    { moq: scenario.moq },
  );

  const actionLabel = resolveLabel(labels, action.labelKey);
  const hint =
    action.hintKey && scenario.moq
      ? resolveLabel(labels, action.hintKey).replace("{moq}", String(scenario.moq))
      : action.hintKey
        ? resolveLabel(labels, action.hintKey)
        : undefined;

  const showPrice = scenario.priceNgwee > 0 && action.kind !== "request_bulk_price";

  return (
    <VerticalShell
      actionBar={
        <VerticalStickyActionBar
          priceNgwee={showPrice ? scenario.priceNgwee : undefined}
          priceAriaLabel={labels.shell.priceAria}
          actionLabel={actionLabel}
          actionDisabled={action.disabled}
          actionHint={hint}
        />
      }
    >
      <header className="flex flex-col gap-2 border-b border-border pb-4">
        <p className="text-sm font-medium uppercase tracking-wide text-text-3">Dev only · V1</p>
        <h1 className="font-display text-2xl text-display-ink">{labels.shell.demoTitle}</h1>
        <p className="text-sm text-text-2">{labels.shell.demoLead}</p>
        <label className="mt-2 flex flex-col gap-1 text-sm text-text-2">
          <span>{labels.shell.scenarioLabel}</span>
          <select
            className="h-11 rounded border border-border bg-surface px-3 text-text"
            value={scenarioId}
            onChange={(event) => setScenarioId(event.target.value as ScenarioId)}
            data-testid="vertical-shell-scenario"
          >
            {scenarios.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
      </header>

      <BaseCard title={scenario.label}>
        <p>
          Vertical: <strong>{scenario.vertical}</strong> · archetype:{" "}
          <strong>{scenario.archetype}</strong>
        </p>
        <p className="mt-2">
          Resolved action: <code>{action.kind}</code> · disabled:{" "}
          <code>{action.disabled ? "yes" : "no"}</code>
        </p>
      </BaseCard>

      <BaseCard title="Trust strip (placeholder)">
        <p>You pay → Held by Convergeo → Released</p>
      </BaseCard>
    </VerticalShell>
  );
}
