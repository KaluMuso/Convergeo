import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";

/** Small product picture beside a cart line; a quiet placeholder when there is none. */
export function CartLineThumb({
  publicId,
  size = 56,
  testId,
}: {
  publicId?: string | null;
  size?: number;
  testId?: string;
}) {
  const id = publicId?.trim();
  return (
    <span
      aria-hidden
      data-testid={testId ?? "cart-thumb"}
      data-has-image={id ? "true" : "false"}
      className="relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded border border-border bg-bg-2 text-text-3"
      style={{ width: size, height: size }}
    >
      {id ? (
        <CloudinaryImageStatic
          publicId={id}
          alt=""
          width={size * 2}
          ratio="1/1"
          sizes={`${size}px`}
          className="h-full w-full product-photo"
        />
      ) : (
        <svg
          viewBox="0 0 24 24"
          width={size / 2}
          height={size / 2}
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5v-9Z" />
          <path d="m3 7.5 9 4.5 9-4.5M12 12v9" />
        </svg>
      )}
    </span>
  );
}
