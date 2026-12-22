import Link from "next/link";

import type { ComponentProps } from "react";

type SecondaryLinkProps = ComponentProps<typeof Link>;

/**
 * Navigation chrome link with viewport prefetch disabled. Footer, header
 * verticals and other secondary hops are not LCP-critical; prefetching them
 * while the user scrolls pulled ~110 KB of RSC per idle viewport on home.
 */
export function SecondaryLink({ prefetch, ...rest }: SecondaryLinkProps) {
  return <Link prefetch={prefetch ?? false} {...rest} />;
}
