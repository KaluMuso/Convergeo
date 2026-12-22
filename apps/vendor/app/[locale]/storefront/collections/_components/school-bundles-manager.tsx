"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorEmptyState, VendorErrorState } from "../../../_components/async-state";
import { ListSkeleton } from "../../../_components/vendor-skeletons";
import {
  createManageClient,
  type ListingSummary,
} from "../../../listings/[id]/edit/_lib/manage-client";
import {
  createCollectionsClient,
  isValidCollectionSlug,
  slugifyBundleName,
  type StorefrontCollection,
} from "../_lib/collections-client";

/** Mirrors `MAX_ITEMS_PER_COLLECTION` in services/api vendor_collections router. */
const MAX_ITEMS_PER_COLLECTION = 50;

export function SchoolBundlesManager({ locale }: { locale: string }) {
  const t = useTranslations("vendor.collections");
  const tSignIn = useTranslations("vendor.profile.actions");
  const { session, loading: sessionLoading } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const api = useMemo(() => createCollectionsClient(getToken), [getToken]);
  const listingsApi = useMemo(() => createManageClient(getToken), [getToken]);

  const [collections, setCollections] = useState<StorefrontCollection[] | null>(null);
  const [listings, setListings] = useState<ListingSummary[] | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [title, setTitle] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [activeCollectionId, setActiveCollectionId] = useState<string | null>(null);
  const [selectedListingIds, setSelectedListingIds] = useState<string[]>([]);
  const [savingItems, setSavingItems] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(() => {
    setListLoading(true);
    setLoadFailed(false);
    Promise.all([api.list(), listingsApi.listListings()])
      .then(([collectionResponse, listingRows]) => {
        setCollections(collectionResponse.items);
        setListings(listingRows);
      })
      .catch(() => {
        setCollections([]);
        setListings([]);
        setLoadFailed(true);
      })
      .finally(() => setListLoading(false));
  }, [api, listingsApi]);

  useEffect(() => {
    if (sessionLoading || !session) {
      return;
    }
    load();
  }, [load, session, sessionLoading]);

  useEffect(() => {
    if (!slugTouched) {
      setSlug(slugifyBundleName(title));
    }
  }, [slugTouched, title]);

  const activeCollection = collections?.find((entry) => entry.id === activeCollectionId) ?? null;

  const createBundle = async () => {
    const trimmed = title.trim();
    const normalizedSlug = slug.trim().toLowerCase();
    if (!trimmed) {
      setFormError(t("errors.nameRequired"));
      return;
    }
    if (!normalizedSlug) {
      setFormError(t("errors.slugRequired"));
      return;
    }
    if (!isValidCollectionSlug(normalizedSlug)) {
      setFormError(t("errors.slugInvalid"));
      return;
    }
    setCreating(true);
    setFormError(null);
    try {
      await api.create({ title: trimmed, slug: normalizedSlug });
      setTitle("");
      setSlug("");
      setSlugTouched(false);
      load();
    } catch {
      setFormError(t("errors.saveFailed"));
    } finally {
      setCreating(false);
    }
  };

  const openItemsEditor = (collection: StorefrontCollection) => {
    setActiveCollectionId(collection.id);
    // Drop items whose listing no longer appears in the vendor list (removed listings),
    // so a save cannot silently keep an entry the picker cannot show or deselect.
    const ids = collection.items.map((item) => item.listing_id);
    const known = listings ? new Set(listings.map((listing) => listing.id)) : null;
    setSelectedListingIds(known ? ids.filter((id) => known.has(id)) : ids);
    setActionError(null);
  };

  const saveItems = async () => {
    if (!activeCollectionId) {
      return;
    }
    if (selectedListingIds.length === 0) {
      setActionError(t("errors.pickListings"));
      return;
    }
    setSavingItems(true);
    setActionError(null);
    try {
      await api.setItems(activeCollectionId, selectedListingIds);
      setActiveCollectionId(null);
      load();
    } catch {
      setActionError(t("errors.saveFailed"));
    } finally {
      setSavingItems(false);
    }
  };

  if (sessionLoading || listLoading || (session && collections === null)) {
    return <ListSkeleton label={t("loading")} rows={3} />;
  }

  if (!session) {
    return (
      <VendorErrorState
        title={t("errors.authRequired")}
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/login`}
          >
            {tSignIn("signIn")}
          </Link>
        }
      />
    );
  }

  if (loadFailed) {
    return (
      <VendorErrorState
        title={t("errors.loadFailed")}
        action={
          <button
            type="button"
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl border border-border px-4 text-sm font-semibold"
            onClick={load}
          >
            {t("errors.loadFailed")}
          </button>
        }
      />
    );
  }

  const bundleList = collections ?? [];

  return (
    <div className="flex min-w-0 flex-col gap-6" data-testid="school-bundles-manager">
      <header className="space-y-2">
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="max-w-prose text-body text-text-2">{t("intro")}</p>
      </header>

      <section className="rounded-lg border border-border bg-surface p-4">
        <h2 className="font-medium text-text">{t("createHeading")}</h2>
        <div className="mt-3 flex min-w-0 flex-col gap-3">
          <label className="flex min-w-0 flex-col gap-1 text-sm">
            {t("nameLabel")}
            <input
              className="min-w-0 rounded border border-border p-2"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={120}
            />
          </label>
          <label className="flex min-w-0 flex-col gap-1 text-sm">
            {t("slugLabel")}
            <input
              className="min-w-0 rounded border border-border p-2 font-mono text-sm"
              value={slug}
              onChange={(event) => {
                setSlugTouched(true);
                setSlug(event.target.value);
              }}
              maxLength={80}
              aria-describedby="bundle-slug-hint"
            />
            <span id="bundle-slug-hint" className="text-xs text-text-3">
              {t("slugHint")}
            </span>
          </label>
          {formError ? (
            <p className="text-sm text-danger" role="alert">
              {formError}
            </p>
          ) : null}
          <button
            type="button"
            disabled={creating}
            className="press-scale inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] sm:w-auto"
            onClick={createBundle}
          >
            {creating ? t("creating") : t("create")}
          </button>
        </div>
      </section>

      <section className="flex min-w-0 flex-col gap-3">
        <h2 className="font-medium text-text">{t("listHeading")}</h2>
        {bundleList.length === 0 ? (
          <VendorEmptyState title={t("empty")} />
        ) : (
          <ul className="m-0 flex list-none flex-col gap-3 p-0">
            {bundleList.map((collection) => (
              <li
                key={collection.id}
                className="rounded-lg border border-border bg-bg-2 p-4"
                data-testid={`bundle-${collection.slug}`}
              >
                <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="font-semibold text-text">{collection.title}</p>
                    <p className="text-sm text-text-3">
                      /{collection.slug} · {t("itemsCount", { count: collection.items.length })}
                    </p>
                    {collection.items.length > 0 ? (
                      <ul className="mt-2 space-y-1 text-sm text-text-2">
                        {collection.items.slice(0, 4).map((item) => (
                          <li key={item.listing_id}>
                            {item.title ?? item.listing_id} · {formatK(item.price_ngwee)}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    className="press-scale inline-flex min-h-11 shrink-0 items-center justify-center rounded-xl border border-border px-4 text-sm font-semibold"
                    onClick={() => openItemsEditor(collection)}
                  >
                    {t("addListings")}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {activeCollection ? (
        <section
          className="rounded-lg border border-primary/30 bg-surface p-4"
          data-testid="bundle-items-editor"
        >
          <h2 className="font-medium text-text">
            {t("addListingsHeading", { title: activeCollection.title })}
          </h2>
          <fieldset className="mt-3 flex min-w-0 flex-col gap-2">
            <legend className="sr-only">{t("listingPickerLabel")}</legend>
            {(listings ?? []).map((listing) => {
              const checked = selectedListingIds.includes(listing.id);
              const label = listing.title?.trim() || listing.id;
              return (
                <label
                  key={listing.id}
                  className="flex min-h-11 min-w-0 items-center gap-2 rounded border border-border px-3 py-2 text-sm"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={!checked && selectedListingIds.length >= MAX_ITEMS_PER_COLLECTION}
                    onChange={(event) => {
                      setSelectedListingIds((current) =>
                        event.target.checked
                          ? [...current, listing.id]
                          : current.filter((id) => id !== listing.id),
                      );
                    }}
                  />
                  <span className="min-w-0 flex-1 truncate">{label}</span>
                  <span className="shrink-0 text-text-3">{formatK(listing.price_ngwee)}</span>
                </label>
              );
            })}
          </fieldset>
          {actionError ? (
            <p className="mt-2 text-sm text-danger" role="alert">
              {actionError}
            </p>
          ) : null}
          <div className="mt-3 flex flex-col gap-2 sm:flex-row">
            <button
              type="button"
              disabled={savingItems}
              className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
              onClick={saveItems}
            >
              {savingItems ? t("savingItems") : t("saveItems")}
            </button>
            <button
              type="button"
              className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl border border-border px-4 text-sm font-semibold"
              onClick={() => setActiveCollectionId(null)}
            >
              {t("cancel")}
            </button>
          </div>
        </section>
      ) : null}
    </div>
  );
}
