export {
  EMAIL_MASK,
  PHONE_MASK,
  REDACTED,
  SENSITIVE_KEY_PARTS,
  TOKEN_MASK,
  browserSentryEnv,
  isSentryTestEndpointEnabled,
  keyIsSensitive,
  resolveEnvironment,
  resolveReleaseSha,
  scrub,
  scrubOrDrop,
  scrubText,
} from "./scrub";
export { bareBreadcrumb, bareEvent, bareRequest } from "./bare-request";
export {
  reportClientError,
  type ClientErrorApplication,
  type ClientErrorBoundary,
  type ClientErrorPayload,
  type ReportClientErrorOptions,
} from "./report-client-error";
export { useReportClientError } from "./use-report-client-error";
