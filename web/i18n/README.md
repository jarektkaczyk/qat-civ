# Languages

The page is English only in this build. `web/js/i18n.js` keeps the machinery: `t("English text")` looks a key up in
`web/i18n/<lang>.json` when the page language is not English. To add a language (Arabic needs right-to-left layout first):
add `<lang>.json` (gettext style, key = the exact English text), a page `web/<lang>/index.html` with `<html lang="<lang>">`,
and read `pipeline/core/i18n.py` for the keys the data files carry. Arabic names of units are kept in the data as `name_ar`.
