/**
 * Client validation + Cloudinary upload for customer clips (≤30 s, ≤30 MB per M17 spec).
 */

export const MAX_CUSTOMER_CLIP_BYTES = 31_457_280;
export const MAX_CUSTOMER_CLIP_DURATION_S = 30;

export type FileProblem = "not_video" | "too_large" | "too_long";

export function validateCustomerClipFile(file: {
  type?: string;
  size?: number;
}): FileProblem | null {
  if (!file.type || !file.type.startsWith("video/")) {
    return "not_video";
  }
  if ((file.size ?? 0) > MAX_CUSTOMER_CLIP_BYTES) {
    return "too_large";
  }
  return null;
}

export function validateCustomerClipDuration(
  seconds: number | null | undefined,
): FileProblem | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) {
    return null;
  }
  return seconds > MAX_CUSTOMER_CLIP_DURATION_S ? "too_long" : null;
}

export function readVideoDuration(file: Blob): Promise<number | null> {
  return new Promise((resolve) => {
    if (typeof document === "undefined" || typeof URL.createObjectURL !== "function") {
      resolve(null);
      return;
    }
    const element = document.createElement("video");
    const objectUrl = URL.createObjectURL(file);
    const done = (value: number | null) => {
      URL.revokeObjectURL(objectUrl);
      resolve(value);
    };
    element.preload = "metadata";
    element.onloadedmetadata = () =>
      done(Number.isFinite(element.duration) ? element.duration : null);
    element.onerror = () => done(null);
    element.src = objectUrl;
  });
}

export type SignedParams = {
  cloud_name: string;
  api_key: string;
  timestamp: number;
  signature: string;
  folder: string;
  eager: string;
  eager_async: string;
  duration: number;
  public_id?: string | null;
  notification_url?: string | null;
  eager_notification_url?: string | null;
};

export function cloudinaryUploadUrl(cloudName: string): string {
  return `https://api.cloudinary.com/v1_1/${encodeURIComponent(cloudName)}/video/upload`;
}

export function buildUploadForm(params: SignedParams, file: Blob, formData: FormData): FormData {
  formData.append("file", file);
  formData.append("api_key", params.api_key);
  formData.append("timestamp", String(params.timestamp));
  formData.append("signature", params.signature);
  formData.append("folder", params.folder);
  formData.append("eager", params.eager);
  formData.append("eager_async", params.eager_async);
  formData.append("duration", String(params.duration));
  if (params.public_id) {
    formData.append("public_id", params.public_id);
  }
  if (params.eager_notification_url) {
    formData.append("eager_notification_url", params.eager_notification_url);
  }
  if (params.notification_url) {
    formData.append("notification_url", params.notification_url);
  }
  return formData;
}

export type UploadHandle = {
  promise: Promise<void>;
  abort: () => void;
};

export function uploadToCloudinary(
  params: SignedParams,
  file: Blob,
  onProgress: (percent: number) => void,
): UploadHandle {
  const request = new XMLHttpRequest();
  const promise = new Promise<void>((resolve, reject) => {
    request.open("POST", cloudinaryUploadUrl(params.cloud_name));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        onProgress(100);
        resolve();
        return;
      }
      reject(new Error(`upload_failed_${request.status}`));
    };
    request.onerror = () => reject(new Error("upload_network_error"));
    request.onabort = () => reject(new Error("upload_aborted"));
    request.send(buildUploadForm(params, file, new FormData()));
  });

  return { promise, abort: () => request.abort() };
}
