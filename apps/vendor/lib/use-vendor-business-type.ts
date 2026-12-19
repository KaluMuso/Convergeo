"use client";

import { useSession } from "@vergeo/auth/use-session";
import { useCallback, useEffect, useMemo, useState } from "react";

import { createOrdersQueueClient } from "../app/[locale]/orders/_components/orders-queue-client";

import {
  readVendorBusinessTypeLocal,
  resolveVendorBusinessType,
  type VendorBusinessType,
} from "./vendor-business-type";

export function useVendorBusinessType(vendorTypeViews: boolean): VendorBusinessType | null {
  const { session } = useSession();
  const userId = session?.user.id ?? null;
  const [type, setType] = useState<VendorBusinessType | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const queueClient = useMemo(() => createOrdersQueueClient(getToken), [getToken]);

  useEffect(() => {
    if (!vendorTypeViews || !userId) {
      setType(null);
      return;
    }

    let cancelled = false;
    const local = readVendorBusinessTypeLocal(userId);
    if (local) {
      setType(local);
      return;
    }

    void queueClient
      .getDashboard()
      .then((dashboard) => {
        if (cancelled) {
          return;
        }
        setType(
          resolveVendorBusinessType({
            preferred: readVendorBusinessTypeLocal(userId),
            businessArchetype: dashboard.business_archetype ?? null,
          }),
        );
      })
      .catch(() => {
        if (!cancelled) {
          setType(null);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [queueClient, userId, vendorTypeViews]);

  return type;
}
