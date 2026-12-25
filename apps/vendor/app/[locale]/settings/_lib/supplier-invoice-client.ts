import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../lib/api-base-url";

export type SupplierInvoiceReceipt = {
  id: string;
  status: "received";
  received_at: string;
};

type SignedUpload = { bucket: string; path: string; token: string; signed_url: string };

const PATH = "/vendor/supplier-invoices";

/**
 * Shop side of the private supplier photo. The shop only ever gets a receipt
 * back (id, "received", date): never a path or a link to the picture.
 */
export function createSupplierInvoiceClient(
  getToken: () => string | null | Promise<string | null>,
) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  return {
    list: () => client.request<{ items: SupplierInvoiceReceipt[] }>(PATH),

    /** Sign, upload the file to private storage, then register it. */
    async send(file: File, brandNote: string): Promise<SupplierInvoiceReceipt> {
      const signed = await client.request<SignedUpload>(`${PATH}/sign`, {
        method: "POST",
        body: JSON.stringify({ file_size_bytes: file.size }),
      });
      const upload = await fetch(signed.signed_url, {
        method: "PUT",
        headers: { "Content-Type": file.type || "image/jpeg", "x-upsert": "false" },
        body: file,
      });
      if (!upload.ok) {
        throw new Error("Signed upload failed");
      }
      return client.request<SupplierInvoiceReceipt>(PATH, {
        method: "POST",
        body: JSON.stringify({
          storage_path: signed.path,
          brand_note: brandNote.trim() === "" ? null : brandNote.trim(),
        }),
      });
    },
  };
}

export type SupplierInvoiceClient = ReturnType<typeof createSupplierInvoiceClient>;
