import ko from "./locales/ko";
import en from "./locales/en";
import zh from "./locales/zh";
import { preferences } from "./preferences";

import staffKo from "./locales/staff-ko";
import staffEn from "./locales/staff-en";
import staffZh from "./locales/staff-zh";
import reviewKo from "./locales/review-ko";
import reviewEn from "./locales/review-en";
import reviewZh from "./locales/review-zh";
const exercise = { ko: reviewKo, en: reviewEn, "zh-Hans": reviewZh };

/** Exercise-only labels must not override the operational status vocabulary. */
export function reviewText(key) {
  const labels = exercise[preferences.locale];
  return Object.hasOwn(labels, key) ? labels[key] : t(key);
}
const dictionary = {
  ko: { ...ko, ...staffKo },
  en: { ...en, ...staffEn },
  "zh-Hans": { ...zh, ...staffZh },
};

export function t(key) {
  return Object.hasOwn(dictionary[preferences.locale], key)
    ? dictionary[preferences.locale][key]
    : (key ?? "—");
}

export function timeOf(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(preferences.locale, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

/** Include local date for historical records spanning several days. */
export function dateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(preferences.locale, {
        dateStyle: "short",
        timeStyle: "medium",
      }).format(date);
}
