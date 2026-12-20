import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages } from "next-intl/server";

import { getSupportEmail, getSupportPhoneDisplay } from "../(marketing)/contact/_components/config";
import { getSocialLinks } from "../(marketing)/contact/_components/social-links";
import { TopUtilityBar } from "../(shop)/_components/top-utility-bar";

type TopUtilityBarSlotProps = {
  locale: string;
};

/** Server wrapper — loads common.* labels for the dark utility strip. */
export async function TopUtilityBarSlot({ locale }: TopUtilityBarSlotProps) {
  const messages = (await getMessages()) as AbstractIntlMessages;
  const tCommon = createTranslator({ locale, messages, namespace: "common" });
  // Config-driven (not a translation): NEXT_PUBLIC_SUPPORT_EMAIL, default support@vergeo5.com.
  const contactEmail = getSupportEmail();
  // Config-driven: hidden unless NEXT_PUBLIC_SUPPORT_WHATSAPP is set.
  const contactPhone = getSupportPhoneDisplay();

  return (
    <TopUtilityBar
      locale={locale}
      labels={{
        ariaLabel: tCommon("utilityBar.ariaLabel"),
        countryCode: tCommon("utilityBar.countryCode"),
        localeAria: tCommon("locale.switchAria"),
        localeNames: {
          en: tCommon("locale.names.en"),
          bem: tCommon("locale.names.bem"),
          nya: tCommon("locale.names.nya"),
          fr: tCommon("locale.names.fr"),
          zh: tCommon("locale.names.zh"),
          sw: tCommon("locale.names.sw"),
        },
        phone: contactPhone,
        email: contactEmail,
        socialAria: tCommon("utilityBar.socialAria"),
        facebookAria: tCommon("utilityBar.facebookAria"),
        instagramAria: tCommon("utilityBar.instagramAria"),
        emailAria: tCommon("utilityBar.emailAria"),
      }}
      links={{
        phoneHref: contactPhone ? `tel:${contactPhone}` : null,
        emailHref: `mailto:${contactEmail}`,
        // Config-driven (NEXT_PUBLIC_SOCIAL_*_URL): a network with no URL is hidden.
        facebook: getSocialLinks().facebook,
        instagram: getSocialLinks().instagram,
      }}
    />
  );
}
