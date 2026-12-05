"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { configApi, type CategoryNode } from "./api";
import {
  presentationListPath,
  slugPresentationToCategory,
  type CategoryPresentation,
  type PresentationUmbrella,
  type SlugCategoryPresentation,
} from "./category-presentation-api";
import { categoryTreeInsetStyle, categoryTreeRowShellClass } from "./category-tree-depth";
import { CategoryPresentationEditor } from "./CategoryPresentationEditor";

type TaxonomySlugUmbrella = Extract<PresentationUmbrella, "service" | "event">;

type TaxonomyNode = {
  id: string;
  slug: string;
  parent_id: string | null;
  name: string;
  path: string | null;
  status: "draft" | "published" | "blocked";
  sort_order: number;
};

function sortSiblings(nodes: TaxonomyNode[]): TaxonomyNode[] {
  return [...nodes].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name));
}

function asCategoryNode(node: TaxonomyNode): CategoryNode {
  return {
    id: node.id,
    parent_id: node.parent_id,
    name: node.name,
    slug: node.slug,
    path: node.path ?? node.slug,
    commission_key: "",
    prohibited: node.status !== "published",
    position: node.sort_order,
  };
}

type Props = {
  umbrella: TaxonomySlugUmbrella;
};

export function TaxonomySlugTreeEditor({ umbrella }: Props) {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<TaxonomyNode[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [presentations, setPresentations] = useState<Map<string, CategoryPresentation>>(
    () => new Map(),
  );
  const [editingLookId, setEditingLookId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, looks] = await Promise.all([
        configApi.request<TaxonomyNode[]>(`/admin/catalog/taxonomy?umbrella=${umbrella}`),
        configApi
          .request<SlugCategoryPresentation[]>(presentationListPath(umbrella))
          .catch(() => [] as SlugCategoryPresentation[]),
      ]);
      setRows(data);
      setPresentations(
        new Map(looks.map((look) => [look.category_slug, slugPresentationToCategory(look)])),
      );
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t, umbrella]);

  useEffect(() => {
    void load();
  }, [load]);

  const childrenByParent = useMemo(() => {
    const map = new Map<string | null, TaxonomyNode[]>();
    for (const row of rows) {
      const key = row.parent_id;
      const bucket = map.get(key) ?? [];
      bucket.push(row);
      map.set(key, bucket);
    }
    for (const [key, bucket] of map.entries()) {
      map.set(key, sortSiblings(bucket));
    }
    return map;
  }, [rows]);

  const reorderSibling = async (node: TaxonomyNode, direction: -1 | 1) => {
    const siblings = childrenByParent.get(node.parent_id) ?? [];
    const index = siblings.findIndex((item) => item.id === node.id);
    const targetIndex = index + direction;
    if (index < 0 || targetIndex < 0 || targetIndex >= siblings.length) {
      return;
    }
    const reordered = [...siblings];
    const current = reordered[index];
    const other = reordered[targetIndex];
    if (!current || !other) {
      return;
    }
    reordered[index] = other;
    reordered[targetIndex] = current;
    await configApi.request(`/admin/catalog/taxonomy/${umbrella}/reorder`, {
      method: "POST",
      body: JSON.stringify({
        parent_id: node.parent_id,
        ordered_ids: reordered.map((item) => item.id),
      }),
    });
    await load();
  };

  const toggleAllowed = async (node: TaxonomyNode) => {
    const nextStatus = node.status === "published" ? "blocked" : "published";
    await configApi.request(`/admin/catalog/taxonomy/${umbrella}/${node.id}/status`, {
      method: "POST",
      body: JSON.stringify({ status: nextStatus }),
    });
    await load();
  };

  const moveUnderParent = async (node: TaxonomyNode, newParentId: string | null) => {
    try {
      await configApi.request(`/admin/catalog/taxonomy/${umbrella}/${node.id}/move`, {
        method: "POST",
        body: JSON.stringify({ parent_id: newParentId || null }),
      });
      await load();
    } catch {
      setError(t("categories.orphanWarning"));
    }
  };

  const handleLookSaved = (categoryId: string, saved: CategoryPresentation | null) => {
    setPresentations((current) => {
      const next = new Map(current);
      if (saved) {
        next.set(categoryId, saved);
      } else {
        next.delete(categoryId);
      }
      return next;
    });
    setEditingLookId(null);
  };

  const renderNode = (node: TaxonomyNode, depth: number) => {
    const look = presentations.get(node.id);
    const siblings = childrenByParent.get(node.parent_id) ?? [];
    const index = siblings.findIndex((item) => item.id === node.id);
    const rootCandidates = childrenByParent.get(null) ?? [];
    const allowed = node.status === "published";

    return (
      <li key={node.id} className="relative space-y-2">
        <div
          className={categoryTreeRowShellClass(depth)}
          style={categoryTreeInsetStyle(depth)}
          data-depth={depth}
        >
          <div>
            {depth > 0 ? (
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                {t("categories.subcategoryLevel", { level: depth + 1 })}
              </p>
            ) : null}
            <p className="text-sm font-medium text-text">{node.name}</p>
            <p className="font-mono text-xs text-muted">{node.path ?? node.slug}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
              aria-expanded={editingLookId === node.id}
              data-testid={`category-look-${node.slug}`}
              onClick={() => setEditingLookId(editingLookId === node.id ? null : node.id)}
            >
              {look ? t("categories.look.editButtonSet") : t("categories.look.editButton")}
            </button>
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
              disabled={index <= 0}
              onClick={() => void reorderSibling(node, -1)}
            >
              {t("categories.moveUp")}
            </button>
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
              disabled={index < 0 || index >= siblings.length - 1}
              onClick={() => void reorderSibling(node, 1)}
            >
              {t("categories.moveDown")}
            </button>
            <div className="flex flex-col gap-0.5">
              <label className="inline-flex min-h-11 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={allowed}
                  onChange={() => void toggleAllowed(node)}
                  data-testid={`category-allowed-${node.slug}`}
                />
                {t("categories.allowedLabel")}
              </label>
              <p className="max-w-xs text-xs text-muted">{t("categories.taxonomyAllowedHint")}</p>
            </div>
            <select
              className="min-h-11 rounded-md border border-border px-2 text-sm"
              value={node.parent_id ?? ""}
              onChange={(event) => {
                const value = event.target.value;
                void moveUnderParent(node, value ? value : null);
              }}
            >
              <option value="">{t("categories.rootOption")}</option>
              {rootCandidates
                .filter((candidate) => candidate.id !== node.id)
                .map((candidate) => (
                  <option key={candidate.id} value={candidate.id}>
                    {candidate.name}
                  </option>
                ))}
            </select>
          </div>
        </div>

        {editingLookId === node.id ? (
          <div style={categoryTreeInsetStyle(depth)}>
            <CategoryPresentationEditor
              category={asCategoryNode(node)}
              parentName={
                node.parent_id
                  ? (rows.find((row) => row.id === node.parent_id)?.name ?? null)
                  : null
              }
              presentation={look}
              presentationUmbrella={umbrella}
              onSaved={(saved) => handleLookSaved(node.id, saved)}
              onClose={() => setEditingLookId(null)}
            />
          </div>
        ) : null}

        {(childrenByParent.get(node.id) ?? []).length > 0 ? (
          <ul className="space-y-2">
            {(childrenByParent.get(node.id) ?? []).map((child) => renderNode(child, depth + 1))}
          </ul>
        ) : null}
      </li>
    );
  };

  if (loading) {
    return <p className="text-sm text-muted">{t("common.loading")}</p>;
  }

  if (error) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-danger">{error}</p>
        <button
          type="button"
          className="inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm"
          onClick={() => void load()}
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  const roots = childrenByParent.get(null) ?? [];

  return <ul className="space-y-3">{roots.map((node) => renderNode(node, 0))}</ul>;
}
