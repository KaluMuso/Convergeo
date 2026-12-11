import { notFound } from "next/navigation";

import { clipsCustomerEnabled } from "../../../../lib/clips-customer-flag";

type LayoutProps = {
  children: React.ReactNode;
};

/** Customer clip moderation is invisible while `clips_customer` is OFF. */
export default async function CustomerClipsLayout({ children }: LayoutProps) {
  if (!(await clipsCustomerEnabled())) {
    notFound();
  }
  return children;
}
