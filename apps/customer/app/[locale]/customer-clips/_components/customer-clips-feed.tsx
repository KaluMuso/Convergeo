"use client";

import { useSession } from "@vergeo/auth/use-session";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { createCustomerClipsClient } from "../../../../lib/customer-clips/client";
import { readStoredDataSaver, writeStoredDataSaver } from "../../clips/_components/playback-policy";

import { CustomerClipCard } from "./customer-clip-card";
import { CustomerDataSaverToggle } from "./data-saver-toggle";
import { CustomerClipsEmpty, CustomerClipsFeedError } from "./feed-states";

import type { CustomerClipPublic } from "../../../../lib/customer-clips/types";

export function CustomerClipsFeed({
  initialItems,
  initialCursor,
}: {
  initialItems: CustomerClipPublic[];
  initialCursor: string | null;
}) {
  const t = useTranslations("customerClips");
  const { session } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const client = useMemo(() => createCustomerClipsClient(getToken), [getToken]);

  const [items, setItems] = useState(initialItems);
  const [cursor, setCursor] = useState(initialCursor);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(false);
  const [dataSaverOn, setDataSaverOn] = useState(true);

  useEffect(() => {
    setDataSaverOn(readStoredDataSaver(window.localStorage));
  }, []);

  const loadMore = useCallback(async () => {
    if (!cursor || loadingMore) return;
    setLoadingMore(true);
    setError(false);
    try {
      const page = await client.feed(cursor);
      setItems((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    } catch {
      setError(true);
    } finally {
      setLoadingMore(false);
    }
  }, [client, cursor, loadingMore]);

  useEffect(() => {
    if (initialItems.length === 0 && initialCursor === null) {
      setError(false);
    }
  }, [initialCursor, initialItems.length]);

  if (items.length === 0) {
    return (
      <MotionSafeMain>
        <CustomerClipsEmpty />
      </MotionSafeMain>
    );
  }

  return (
    <MotionSafeMain>
      <a href="#customer-clips-list" className="sr-only focus:not-sr-only">
        {t("feed.skipToContent")}
      </a>
      <header className="mb-4 flex flex-col gap-2">
        <h1 className="font-display text-h2 text-display-ink">{t("feed.title")}</h1>
        <CustomerDataSaverToggle
          on={dataSaverOn}
          onChange={(next) => {
            setDataSaverOn(next);
            writeStoredDataSaver(window.localStorage, next);
          }}
        />
      </header>
      <ul
        id="customer-clips-list"
        className="flex flex-col gap-6"
        data-testid="customer-clips-list"
      >
        {items.map((clip) => (
          <li key={clip.id}>
            <CustomerClipCard clip={clip} />
          </li>
        ))}
      </ul>
      {cursor ? (
        <button
          type="button"
          data-testid="customer-clips-load-more"
          disabled={loadingMore}
          onClick={() => void loadMore()}
          className="tap mx-auto mt-6 flex min-h-11 items-center rounded-full border border-border bg-surface px-4 py-2 text-sm font-medium text-text disabled:opacity-50"
        >
          {t("feed.loadMore")}
        </button>
      ) : null}
      {error ? <CustomerClipsFeedError onRetry={() => void loadMore()} /> : null}
    </MotionSafeMain>
  );
}

function MotionSafeMain({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto w-full max-w-lg px-4 pb-16 pt-6 motion-reduce:transition-none">
      {children}
    </main>
  );
}
