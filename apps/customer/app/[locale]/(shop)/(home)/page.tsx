import ShopHomePage, { generateMetadata, generateStaticParams } from "../home-page";

/**
 * The homepage lives in its own route group so the shop skeleton (`./loading.tsx`)
 * covers only `/`, not the event and service detail pages (they need a real 404, #1779).
 * Segment config must be a literal export here, not a re-export.
 */
export const revalidate = 60;

export { generateMetadata, generateStaticParams };
export default ShopHomePage;
