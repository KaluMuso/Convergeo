import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages } from "next-intl/server";

import {
  buildWhatsappLink,
  getSupportEmail,
  getSupportPhoneDisplay,
  getSupportPhoneTelHref,
} from "../(marketing)/contact/_components/config";
import { getSocialLinks } from "../(marketing)/contact/_components/social-links";
import { TopUtilityBar } from "../(shop)/_components/top-utility-bar";

type TopUtilityBarSlotProps = {
  locale: string;
};

/** Server wrapper — loads common.* labels for the dark utility strip. */
export async function TopUtilityBarSlot({ locale }: TopUtilityBarSlotProps) {
  const messages = (await getMessages()) as AbstractIntlMessages;
  const tCommon = createTranslator({ locale, messages, namespace: "common" });
  const contactEmail = getSupportEmail();
  const contactPhone = getSupportPhoneDisplay();
  const whatsappHref = buildWhatsappLink();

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
        whatsappAria: tCommon("utilityBar.whatsappAria"),
        whatsappLabel: tCommon("utilityBar.whatsappLabel"),
      }}
      links={{
        phoneHref: getSupportPhoneTelHref(),
        whatsappHref,
        emailHref: `mailto:${contactEmail}`,
        facebook: getSocialLinks().facebook,
        instagram: getSocialLinks().instagram,
      }}
    />
  );
}
