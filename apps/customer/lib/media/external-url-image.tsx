type ExternalUrlImageProps = {
  src: string;
  alt: string;
  className?: string;
  width?: number;
  height?: number;
  priority?: boolean;
  srcSet?: string;
  sizes?: string;
};

/** Absolute logo/cover URLs — lazy native img (not CSS background-image). */
export function ExternalUrlImage({
  src,
  alt,
  className,
  width = 112,
  height = 112,
  priority = false,
  srcSet,
  sizes,
}: ExternalUrlImageProps) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- arbitrary vendor URLs; Cloudinary uses CloudinaryImageStatic.
    <img
      src={src}
      srcSet={srcSet}
      sizes={sizes}
      alt={alt}
      width={width}
      height={height}
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority ? "high" : undefined}
      decoding="async"
      className={className}
    />
  );
}
