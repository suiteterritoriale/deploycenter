import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import { LANGUAGES_ALLOWED, LANGUAGE_LOCAL_STORAGE } from "./conf";
import resources from "./translations.json";

// The UI is in French only for now: the language is forced, and the detection
// settings are unused while LanguageDetector is off.

i18n
  // .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources,
    fallbackLng: "fr-fr",
    // Force french as default language for now.
    lng: "fr-fr",
    detection: {
      order: ["cookie", "navigator"],
      caches: ["cookie"],
      lookupCookie: "drive_language",
      cookieMinutes: 525600,
      cookieOptions: {
        path: "/",
        sameSite: "lax",
      },
    },
    interpolation: {
      escapeValue: false,
    },
    preload: LANGUAGES_ALLOWED,
  })
  .catch(() => {
    throw new Error("i18n initialization failed");
  });

// Save language in local storage
i18n.on("languageChanged", (lng) => {
  if (typeof window !== "undefined") {
    localStorage.setItem(LANGUAGE_LOCAL_STORAGE, lng);
  }
});

export default i18n;
