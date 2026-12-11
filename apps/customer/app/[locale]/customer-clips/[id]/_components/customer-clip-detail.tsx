"use client";

import { CustomerClipCard } from "../../_components/customer-clip-card";

import type { CustomerClipPublic } from "../../../../../lib/customer-clips/types";

export function CustomerClipDetail({ clip }: { clip: CustomerClipPublic }) {
  return (
    <div className="mx-auto max-w-lg px-4 py-6">
      <CustomerClipCard clip={clip} />
    </div>
  );
}
