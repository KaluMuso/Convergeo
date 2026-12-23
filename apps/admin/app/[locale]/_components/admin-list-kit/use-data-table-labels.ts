"use client";

import { useTranslations } from "next-intl";
import { useMemo } from "react";

import type { DataTableLabels } from "@vergeo/ui/src/data-table";

/** Shared sort/pagination labels for DataTableView on admin lists. */
export function useAdminDataTableLabels(): DataTableLabels {
  const t = useTranslations("admin.listKit.table");
  return useMemo(
    () => ({
      sortAscending: (column: string) => t("sortAscending", { column }),
      sortDescending: (column: string) => t("sortDescending", { column }),
      sortable: (column: string) => t("sortable", { column }),
      paginationAriaLabel: t("paginationAria"),
      paginationPrevious: t("paginationPrevious"),
      paginationNext: t("paginationNext"),
      paginationPage: (page: number) => t("paginationPage", { page }),
    }),
    [t],
  );
}
