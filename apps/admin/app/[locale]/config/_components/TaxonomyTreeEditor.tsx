"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { configApi } from "./api";
import { treeDepthStyle, treeNestClass } from "./category-tree-depth";
import { CategoryPresentationEditor } from "./CategoryPresentationEditor";

import type { CategoryNode } from "./api";
import type { CategoryPresentation } from "./category-presentation-api";

export type TaxonomyUmbrellaTab = "product" | "service" | "event";

export type TaxonomyEditorUmbrella = Exclude<TaxonomyUmbrellaTab, "product">;

type TaxonomyNode = {
  id: string;
  slug: string;
  parent_id: string | null;
  name: string;
  path: string | null;
  status: "draft" | "published" | "blocked";
  sort_order: number;
  show_in_customer: boolean;
};

function sortSiblings(nodes: TaxonomyNode[]): TaxonomyNode[] {
  return [...nodes].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name));
}

type Props = {
  umbrella: TaxonomyEditorUmbrella;
};

export function TaxonomyTreeEditor({ umbrella }: Props) {
  const t = useTranslations("admin.config.categories");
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
          .request<CategoryPresentation[]>(
            `/admin/config/taxonomy-presentations?umbrella=${umbrella}`,
          )
          .catch(() => [] as CategoryPresentation[]),
      ]);
      setRows(data);
      setPresentations(new Map(looks.map((look) => [look.category_id, look])));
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
    const moved = reordered[index];
    if (!moved) {
      return;
    }
    reordered.splice(index, 1);
    reordered.splice(targetIndex, 0, moved);
    await configApi.request(`/admin/catalog/taxonomy/${umbrella}/reorder`, {
      method: "POST",
      body: JSON.stringify({
        parent_id: node.parent_id,
        ordered_ids: reordered.map((item) => item.id),
      }),
    });
    await load();
  };

  const toggleVisibility = async (node: TaxonomyNode) => {
    const nextStatus = node.status === "blocked" ? "published" : "blocked";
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
        body: JSON.stringify({ parent_id: newParentId }),
      });
      await load();
    } catch {
      setError(t("moveError"));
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

  const presentationCategory = (node: TaxonomyNode): CategoryNode => ({
    id: node.id,
    parent_id: node.parent_id,
    name: node.name,
    slug: node.slug,
    path: node.path ?? node.slug,
    commission_key: "",
    prohibited: node.status === "blocked",
    position: node.sort_order,
  });

  const renderNode = (node: TaxonomyNode, depth: number) => {
    const look = presentations.get(node.id);
    const siblings = childrenByParent.get(node.parent_id) ?? [];
    const index = siblings.findIndex((item) => item.id === node.id);
    const rootCandidates = childrenByParent.get(null) ?? [];
    const allowed = node.status !== "blocked";
    const nest = treeNestClass(depth);
    const depthStyle = treeDepthStyle(depth);

    return (
      <li key={node.id} className="space-y-2">
        <div
          className={`flex flex-col gap-2 rounded-md border border-border p-3 sm:flex-row sm:items-center sm:justify-between ${nest}`}
          style={depthStyle}
        >
          <div>
            <p className="text-sm font-medium text-text">
              {depth > 0 ? (
                <span className="mr-1 text-muted" aria-hidden="true">
                  {"└"}
                </span>
              ) : null}
              {node.name}
            </p>
            <p className="font-mono text-xs text-muted">{node.path ?? node.slug}</p>
            {node.status === "draft" ? (
              <p className="text-xs text-warning">{t("taxonomyStatus.draft")}</p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
              aria-expanded={editingLookId === node.id}
              data-testid={`taxonomy-look-${node.slug}`}
              onClick={() => setEditingLookId(editingLookId === node.id ? null : node.id)}
            >
              {look ? t("look.editButtonSet") : t("look.editButton")}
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
            <label className="inline-flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={allowed}
                onChange={() => void toggleVisibility(node)}
              />
              {allowed ? t("common.allowed") : t("taxonomyStatus.blocked")}
            </label>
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
        <p className="text-xs text-muted" style={depthStyle}>
          {t("taxonomyAllowedHelp")}
        </p>

        {editingLookId === node.id ? (
          <div style={depthStyle} className={nest}>
            <CategoryPresentationEditor
              category={presentationCategory(node)}
              presentation={look}
              presentationPaths={{
                put: `/admin/config/taxonomy-presentations/${umbrella}/${node.id}`,
                delete: `/admin/config/taxonomy-presentations/${umbrella}/${node.id}`,
              }}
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

  return (
    <ul className="space-y-3" data-testid={`taxonomy-tree-${umbrella}`}>
      {roots.map((node) => renderNode(node, 0))}
    </ul>
  );
}
