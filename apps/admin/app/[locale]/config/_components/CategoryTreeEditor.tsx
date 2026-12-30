"use client";

import { notify } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useId, useMemo, useState } from "react";

import { ConfirmModal } from "../../_components/ConfirmModal";

import { configApi, type CategoryNode } from "./api";
import { categoryTreeInsetStyle, categoryTreeRowShellClass } from "./category-tree-depth";
import { CategoryPresentationEditor } from "./CategoryPresentationEditor";

import type { CategoryPresentation } from "./category-presentation-api";

function sortSiblings(nodes: CategoryNode[]): CategoryNode[] {
  return [...nodes].sort((a, b) => a.position - b.position || a.name.localeCompare(b.name));
}

type PendingConfirm =
  | { kind: "prohibited"; node: CategoryNode; next: boolean }
  | { kind: "parent"; node: CategoryNode; newParentId: string | null };

type SaveNotice = { kind: "success" | "error"; message: string; retry?: () => void };

export function CategoryTreeEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<CategoryNode[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [moveChildrenPrompt, setMoveChildrenPrompt] = useState<{
    node: CategoryNode;
    newParentId: string | null;
  } | null>(null);
  const [presentations, setPresentations] = useState<Map<string, CategoryPresentation>>(
    () => new Map(),
  );
  const [editingLookId, setEditingLookId] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<SaveNotice | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const prohibitedFieldId = useId();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, looks] = await Promise.all([
        configApi.request<CategoryNode[]>("/admin/config/categories"),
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

  const parentName = (parentId: string | null) => {
    if (!parentId) {
      return t("categories.rootOption");
    }
    return rows.find((row) => row.id === parentId)?.name ?? t("categories.parentUnknown");
  };

  const recordSaveSuccess = () => {
    const message = t("categories.saveSuccess");
    setSaveNotice({ kind: "success", message });
    notify.success(message);
  };

  const recordSaveFailure = () => {
    setSaveNotice({ kind: "error", message: t("categories.saveFailed") });
  };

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
    setActionBusy(true);
    setSaveNotice(null);
    try {
      await configApi.request("/admin/config/categories/reorder", {
        method: "POST",
        body: JSON.stringify({
          moves: [
            { id: node.id, parent_id: node.parent_id, position: other.position },
            { id: other.id, parent_id: other.parent_id, position: node.position },
          ],
        }),
      });
      recordSaveSuccess();
      await load();
    } catch {
      recordSaveFailure();
    } finally {
      setActionBusy(false);
    }
  };

  const applyProhibited = async (node: CategoryNode, next: boolean) => {
    setActionBusy(true);
    setConfirmError(null);
    try {
      await configApi.request(`/admin/config/categories/${node.id}`, {
        method: "PATCH",
        body: JSON.stringify({ prohibited: next }),
      });
      recordSaveSuccess();
      setPendingConfirm(null);
      await load();
      return true;
    } catch {
      setConfirmError(t("categories.saveFailed"));
      return false;
    } finally {
      setActionBusy(false);
    }
  };

  const moveUnderParent = async (
    node: CategoryNode,
    newParentId: string | null,
    includeChildren: boolean,
  ) => {
    setActionBusy(true);
    setConfirmError(null);
    try {
      await configApi.request(`/admin/config/categories/${node.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          parent_id: newParentId,
          move_children: includeChildren,
        }),
      });
      setMoveChildrenPrompt(null);
      recordSaveSuccess();
      setPendingConfirm(null);
      await load();
      return true;
    } catch {
      if (includeChildren) {
        setSaveNotice({
          kind: "error",
          message: t("categories.saveFailed"),
          retry: () => void moveUnderParent(node, newParentId, true),
        });
      } else {
        setConfirmError(t("categories.saveFailed"));
      }
      return false;
    } finally {
      setActionBusy(false);
    }
  };

  const confirmPending = async () => {
    if (!pendingConfirm) {
      return false;
    }
    if (pendingConfirm.kind === "prohibited") {
      return applyProhibited(pendingConfirm.node, pendingConfirm.next);
    }
    const childCount = childrenByParent.get(pendingConfirm.node.id)?.length ?? 0;
    if (childCount > 0) {
      setMoveChildrenPrompt({
        node: pendingConfirm.node,
        newParentId: pendingConfirm.newParentId,
      });
      setPendingConfirm(null);
      return true;
    }
    setMoveChildrenPrompt(null);
    return moveUnderParent(pendingConfirm.node, pendingConfirm.newParentId, false);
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
    const parentSelectId = `${prohibitedFieldId}-parent-${node.id}`;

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
              disabled={index <= 0 || actionBusy}
              onClick={() => void reorderSibling(node, -1)}
            >
              {t("categories.moveUp")}
            </button>
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
              disabled={index < 0 || index >= siblings.length - 1 || actionBusy}
              onClick={() => void reorderSibling(node, 1)}
            >
              {t("categories.moveDown")}
            </button>
            <label
              className="inline-flex min-h-11 min-w-11 cursor-pointer items-center gap-2 px-1 text-sm"
              title={t("categories.prohibitedHint")}
            >
              <input
                type="checkbox"
                className="size-5 shrink-0"
                checked={node.prohibited}
                disabled={actionBusy}
                onChange={() => {
                  setConfirmError(null);
                  setPendingConfirm({
                    kind: "prohibited",
                    node,
                    next: !node.prohibited,
                  });
                }}
                aria-describedby="category-prohibited-help"
              />
              {t("categories.prohibitedLabel")}
            </label>
            <div className="flex min-h-11 flex-col justify-center gap-0.5">
              <label htmlFor={parentSelectId} className="text-xs font-medium text-muted">
                {t("categories.parentLabel")}
              </label>
              <select
                id={parentSelectId}
                className="min-h-11 rounded-md border border-border px-2 text-sm"
                value={node.parent_id ?? ""}
                disabled={actionBusy}
                onChange={(event) => {
                  const value = event.target.value;
                  const newParentId = value ? value : null;
                  if (newParentId === node.parent_id) {
                    return;
                  }
                  setConfirmError(null);
                  setPendingConfirm({
                    kind: "parent",
                    node,
                    newParentId,
                  });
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

        {moveChildrenPrompt?.node.id === node.id ? (
          <div
            className="rounded-md border border-warning/50 bg-warning/10 p-3 text-sm"
            style={categoryTreeInsetStyle(depth)}
            data-testid="category-move-children-prompt"
          >
            <p>{t("categories.moveChildrenPrompt")}</p>
            <button
              type="button"
              className="mt-2 inline-flex min-h-11 items-center rounded-md bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)]"
              disabled={actionBusy}
              onClick={() => void moveUnderParent(node, moveChildrenPrompt.newParentId, true)}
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

  const confirmTitle =
    pendingConfirm?.kind === "prohibited"
      ? pendingConfirm.next
        ? t("categories.confirmProhibitedOnTitle")
        : t("categories.confirmProhibitedOffTitle")
      : pendingConfirm?.kind === "parent"
        ? t("categories.confirmParentTitle")
        : "";

  const confirmSummary =
    pendingConfirm?.kind === "prohibited" ? (
      <p>
        {pendingConfirm.next
          ? t("categories.confirmProhibitedOnBody", { name: pendingConfirm.node.name })
          : t("categories.confirmProhibitedOffBody", { name: pendingConfirm.node.name })}
      </p>
    ) : pendingConfirm?.kind === "parent" ? (
      <p>
        {t("categories.confirmParentBody", {
          name: pendingConfirm.node.name,
          parent: parentName(pendingConfirm.newParentId),
        })}
      </p>
    ) : null;

  return (
    <div className="min-w-0 max-w-full space-y-3">
      {saveNotice ? (
        <p
          role={saveNotice.kind === "error" ? "alert" : "status"}
          className={`text-sm ${saveNotice.kind === "error" ? "text-danger" : "text-success"}`}
          data-testid="category-tree-save-notice"
        >
          {saveNotice.message}
          {saveNotice.kind === "error" ? (
            saveNotice.retry ? (
              <button
                type="button"
                className="ml-2 inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
                onClick={() => {
                  const retry = saveNotice.retry;
                  setSaveNotice(null);
                  retry?.();
                }}
              >
                {t("common.retry")}
              </button>
            ) : (
              <button
                type="button"
                className="ml-2 inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm"
                onClick={() => setSaveNotice(null)}
              >
                {t("categories.dismissNotice")}
              </button>
            )
          ) : null}
        </p>
      ) : null}
      <p id="category-prohibited-help" className="text-sm text-muted">
        {t("categories.prohibitedHint")}
      </p>
      <ul className="space-y-3">{roots.map((node) => renderNode(node, 0))}</ul>

      <ConfirmModal
        open={pendingConfirm !== null}
        title={confirmTitle}
        summary={confirmSummary}
        confirmLabel={t("categories.confirmApply")}
        destructive={pendingConfirm?.kind === "prohibited" && pendingConfirm.next}
        canConfirm={!actionBusy}
        error={confirmError}
        onClose={() => {
          if (actionBusy) {
            return;
          }
          setPendingConfirm(null);
          setConfirmError(null);
        }}
        onConfirm={confirmPending}
        data-testid="category-tree-confirm"
      />
    </div>
  );
}
