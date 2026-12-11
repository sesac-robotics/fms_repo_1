/** Build only role-permitted menu items. Server routes independently authorize users. */
export function navigation(account, menus, locale, translate) {
  const keys = ["overview", "trips", "customers", "logs", "tests", "codes"];
  if (account?.role === "ADMIN") {
    keys.push("members", "menu");
    if (account.demo) keys.push("scenarioReview");
  }
  keys.push("settings");
  const configured = new Map(menus.map((row) => [row.key, row]));
  const label = { ko: "labelKo", en: "labelEn", "zh-Hans": "labelZh" }[locale];
  return keys
    .filter(
      (key) =>
        ["menu", "settings"].includes(key) ||
        configured.get(key)?.visible !== false,
    )
    .map((key, index) => ({
      key,
      label: configured.get(key)?.[label] || translate(key),
      position: configured.get(key)?.position ?? (index + 1) * 10,
    }))
    .sort((left, right) => left.position - right.position);
}
