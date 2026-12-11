import { QrCode } from "@vergeo/ui/src/qr";

import type { StickerSize } from "../../../../lib/shop-sticker";

/**
 * The printable sheet. Fixed physical size (A5 148x210mm, A6 105x148mm) so it fills exactly one
 * page, plain black on white (scanners need contrast, theme tokens are ignored on purpose).
 */
const SHEET_CLASSES: Record<StickerSize, string> = {
  a5: "h-[210mm] w-[148mm] gap-[4mm] p-[10mm]",
  a6: "h-[148mm] w-[105mm] gap-[2mm] p-[6mm]",
};

const NAME_CLASSES: Record<StickerSize, string> = {
  a5: "text-3xl",
  a6: "text-xl",
};

const QR_CLASSES: Record<StickerSize, string> = {
  a5: "h-[100mm] w-[100mm]",
  a6: "h-[66mm] w-[66mm]",
};

export type StickerSheetLabels = {
  sheet: string;
  brand: string;
  scan: string;
  qrTitle: string;
  visit: string;
};

type StickerSheetProps = {
  size: StickerSize;
  shopName: string;
  qrValue: string;
  labels: StickerSheetLabels;
};

export function StickerSheet({ size, shopName, qrValue, labels }: StickerSheetProps) {
  return (
    <section
      className={`sticker-sheet mx-auto box-border flex flex-col items-center overflow-hidden border border-border bg-white text-center text-black shadow-1 ${SHEET_CLASSES[size]}`}
      data-testid="sticker-sheet"
      data-size={size}
      aria-label={labels.sheet}
    >
      <p className="text-lg font-bold tracking-wide">{labels.brand}</p>
      <h2 className={`line-clamp-2 break-words font-extrabold leading-tight ${NAME_CLASSES[size]}`}>
        {shopName}
      </h2>
      <p className="text-base font-medium">{labels.scan}</p>
      <QrCode
        value={qrValue}
        title={labels.qrTitle}
        level="Q"
        size={380}
        className={QR_CLASSES[size]}
      />
      <p className="break-all text-sm font-semibold" data-testid="sticker-address">
        {labels.visit}
      </p>
    </section>
  );
}
