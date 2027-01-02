import { Button } from "@vergeo/ui/src/button";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { useTranslations } from "next-intl";
import { useId, useLayoutEffect, useRef } from "react";

import type { AdCreative } from "./feed-types";

export default function OutsideAdSheet({ ad }: { ad: AdCreative }) {
  const t = useTranslations("catalog.home.feed");
  const title = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  function dismiss() {
    if (window.history.state?.outsideAd === ad.placement_id) window.history.back();
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby={title}
      onKeyDown={(event) => {
        // Keep arrow keys from moving the hero behind the dialog.
        event.stopPropagation();
      }}
      onCancel={(event) => {
        event.preventDefault();
        dismiss();
      }}
      className="fixed inset-x-0 top-auto bottom-0 mx-auto mb-0 max-h-[90dvh] w-full max-w-sm overflow-y-auto rounded-t-lg bg-surface p-4 text-left text-text shadow-1 backdrop:bg-black/50 sm:my-auto sm:top-0 sm:rounded-lg"
    >
      <div className="flex flex-col gap-3 [overflow-wrap:anywhere]">
        <CloudinaryImageStatic
          publicId={ad.image_public_id}
          alt=""
          width={768}
          ratio="16/9"
          sizes="(max-width: 384px) 100vw, 384px"
          className="w-full rounded-lg object-cover"
        />
        <p className="text-sm text-muted">
          {t("sponsored")} · {ad.advertiser_name}
        </p>
        <h2 id={title} className="font-display text-h3 text-display-ink">
          {ad.headline}
        </h2>
        <bdi dir="ltr" className="text-sm text-muted">
          {ad.cta_href}
        </bdi>
        <LinkButton
          href={ad.cta_href}
          target="_blank"
          rel="sponsored noopener noreferrer"
          onClick={dismiss}
        >
          {t("visitWebsite")}
        </LinkButton>
        <Button
          type="button"
          variant="secondary"
          loadingLabel={t("stayOnConvergeo")}
          onClick={dismiss}
        >
          {t("stayOnConvergeo")}
        </Button>
      </div>
    </dialog>
  );
}
