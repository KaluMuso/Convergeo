"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { configApi, type CategoryNode } from "./api";
import { categoryTreeInsetStyle, categoryTreeRowShellClass } from "./category-tree-depth";
import { CategoryPresentationEditor } from "./CategoryPresentationEditor";

import type { CategoryPresentation } from "./category-presentation-api";

function sortSiblings(nodes: CategoryNode[]): CategoryNode[] {
  return [...nodes].sort((a, b) => a.position - b.position || a.name.localeCompare(b.name));
}

export function CategoryTreeEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<CategoryNode[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [moveChildrenId, setMoveChildrenId] = useState<string | null>(null);
  const [presentations, setPresentations] = useState<Map<string, CategoryPresentation>>(
    () => new Map(),
  );
  const [editingLookId, setEditingLookId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, looks] = await Promise.all([
        configApi.request<CategoryNode[]>("/admin/config/categories"),
        // Icons/banners are optional: a failure here must not hide the tree.
        configApi
          .request<CategoryPresentation[]>("/admin/config/categories/presentations")
          .catch(() => [] as CategoryPresentation[]),
      ]);
      setRows(data);
      setPresentations(new Map(looks.map((look) => [look.category_id, look])));
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const childrenByParent = useMemo(() => {
    const map = new Map<string | null, CategoryNode[]>();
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

  const reorderSibling = async (node: CategoryNode, direction: -1 | 1) => {
    const siblings = childrenByParent.get(node.parent_id) ?? [];
    const index = siblings.findIndex((item) => item.id === node.id);
    const targetIndex = index + direction;
    if (index < 0 || targetIndex < 0 || targetIndex >= siblings.length) {
      return;
    }
    const other = siblings[targetIndex];
    if (!other) {
      return;
    }
    await configApi.request("/admin/config/categories/reorder", {
      method: "POST",
      body: JSON.stringify({
        moves: [
          { id: node.id, parent_id: node.parent_id, position: other.position },
          { id: other.id, parent_id: other.parent_id, position: node.position },
        ],
      }),
    });
    await load();
  };

  const toggleProhibited = async (node: CategoryNode) => {
    await configApi.request(`/admin/config/categories/${node.id}`, {
      method: "PATCH",
      body: JSON.stringify({ prohibited: !node.prohibited }),
    });
    await load();
  };

  const moveUnderParent = async (node: CategoryNode, newParentId: string | null) => {
    const childCount = childrenByParent.get(node.id)?.length ?? 0;
    if (childCount > 0 && moveChildrenId !== node.id) {
      setMoveChildrenId(node.id);
      return;
    }

    try {
      await configApi.request(`/admin/config/categories/${node.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          parent_id: newParentId,
          move_children: moveChildrenId === node.id,
        }),
      });
      setMoveChildrenId(null);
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

  const renderNode = (node: CategoryNode, depth: number) => {
    const look = presentations.get(node.id);
    const siblings = childrenByParent.get(node.parent_id) ?? [];
    const index = siblings.findIndex((item) => item.id === node.id);
    const rootCandidates = childrenByParent.get(null) ?? [];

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
            <p className="font-mono text-xs text-muted">{node.path}</p>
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
            <label
              className="inline-flex min-h-11 items-center gap-2 text-sm"
              title={t("categories.prohibitedHint")}
            >
              <input
                type="checkbox"
                checked={node.prohibited}
                onChange={() => void toggleProhibited(node)}
                aria-describedby="category-prohibited-help"
              />
              {t("categories.prohibitedLabel")}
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

        {editingLookId === node.id ? (
          <div style={categoryTreeInsetStyle(depth)}>
            <CategoryPresentationEditor
              category={node}
              parentName={
                node.parent_id
                  ? (rows.find((row) => row.id === node.parent_id)?.name ?? null)
                  : null
              }
              presentation={look}
              onSaved={(saved) => handleLookSaved(node.id, saved)}
              onClose={() => setEditingLookId(null)}
            />
          </div>
        ) : null}

        {moveChildrenId === node.id ? (
          <div
            className="rounded-md border border-warning/50 bg-warning/10 p-3 text-sm"
            style={categoryTreeInsetStyle(depth)}
          >
            <p>{t("categories.moveChildrenPrompt")}</p>
            <button
              type="button"
              className="mt-2 inline-flex min-h-11 items-center rounded-md bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)]"
              onClick={() => void moveUnderParent(node, node.parent_id)}
            >
              {t("categories.moveChildrenConfirm")}
            </button>
          </div>
        ) : null}

        {(childrenByParent.get(node.id) ?? []).length > 0 ? (
          <ul className="ml-4 space-y-2 border-l-2 border-primary/40 pl-5 sm:ml-6 sm:pl-6">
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

  if (roots.length === 0) {
    return (
      <div
        className="rounded-lg border border-dashed border-border p-6 text-center"
        data-testid="category-tree-empty"
      >
        <p className="font-medium text-text">{t("categories.treeEmptyTitle")}</p>
        <p className="mt-1 text-sm text-muted">{t("categories.treeEmptyBody")}</p>
      </div>
    );
  }

  return (
    <div className="min-w-0 max-w-full space-y-3">
      <p id="category-prohibited-help" className="text-sm text-muted">
        {t("categories.prohibitedHint")}
      </p>
      <ul className="space-y-3">{roots.map((node) => renderNode(node, 0))}</ul>
    </div>
  );
}
