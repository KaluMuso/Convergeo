/** In-page anchor for the report form (order emails use the same fragment). */
export const REPORT_PROBLEM_HEADING_ID = "report-problem-heading";

const REPORT_PROBLEM_STATUSES = new Set(["shipped", "delivered", "completed"]);

export function shouldShowReportProblem(status: string): boolean {
  return REPORT_PROBLEM_STATUSES.has(status);
}
