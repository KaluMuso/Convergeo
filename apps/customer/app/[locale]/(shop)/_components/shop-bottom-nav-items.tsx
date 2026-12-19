import { IconAccount, IconAsk, IconHome, IconOrders, IconSearch } from "@vergeo/ui/src/icons";

import type { BottomNavItem } from "@vergeo/ui/src/bottom-nav";

export type ShopBottomNavItem = Omit<BottomNavItem, "active">;

type BuildShopBottomNavItemsOptions = {
  locale: string;
  labels: {
    home: string;
    browse: string;
    ask: string;
    orders: string;
    account: string;
  };
  askVergeo: boolean;
};

/** Shared bottom-nav tabs for shop + account chrome (Ask omitted when ``ask_vergeo`` is off). */
export function buildShopBottomNavItems({
  locale,
  labels,
  askVergeo,
}: BuildShopBottomNavItemsOptions): ShopBottomNavItem[] {
  return [
    {
      key: "home",
      icon: <IconHome />,
      label: labels.home,
      href: `/${locale}`,
    },
    {
      key: "browse",
      icon: <IconSearch />,
      label: labels.browse,
      href: `/${locale}/search`,
    },
    ...(askVergeo
      ? [
          {
            key: "ask",
            icon: <IconAsk />,
            label: labels.ask,
            href: `/${locale}/ask`,
          } satisfies ShopBottomNavItem,
        ]
      : []),
    {
      key: "orders",
      icon: <IconOrders />,
      label: labels.orders,
      href: `/${locale}/account/orders`,
    },
    {
      key: "account",
      icon: <IconAccount />,
      label: labels.account,
      href: `/${locale}/account`,
    },
  ];
}
