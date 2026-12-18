// Light, dark, or whatever the machine is doing — Shared Memory's theme toggle.
//
// One button cycles the three states, in Memory's order. The choice is stored
// under "alfred-theme", the key the Memory console uses, and applied as
// data-theme on <html>; "system" removes the attribute so tokens.css follows
// the OS. The dashboard is dark until the reader chooses otherwise. The inline script in index.html's <head> applies the stored choice
// before the first paint, so a reader who chose dark never sees a light flash.
const THEMES = ["system", "light", "dark"];
const THEME_LABEL = {system: "Theme: following the system", light: "Theme: light", dark: "Theme: dark"};
// The icon is the state (contrast, sun, moon), drawn at Memory's 16px / 1.5 stroke.
const THEME_ICON = {
  system: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
  light: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  dark: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
};
// With no stored choice a page gets the theme its <html> tag asks for in
// data-theme-default. The dashboard asks for dark; the embedded chat asks for
// nothing, so it follows the system as before.
function defaultTheme(){
  try { const t = document.documentElement.dataset.themeDefault; return THEMES.includes(t) ? t : "system"; }
  catch (e) { return "system"; }
}
// A page whose <html> tag carries data-theme-lock has one theme and no choice.
// The Estate is dark only (decision 0086), so the dashboard locks to dark and
// a stored choice is not read. The embedded chat has no lock.
function themeLock(){
  try { const t = document.documentElement.dataset.themeLock; return THEMES.includes(t) ? t : null; }
  catch (e) { return null; }
}
function currentTheme(){
  const lock = themeLock();
  if (lock) return lock;
  try { const t = localStorage.getItem("alfred-theme"); return THEMES.includes(t) ? t : defaultTheme(); }
  catch (e) { return defaultTheme(); }
}
function applyTheme(t){
  if (t === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  const b = document.getElementById("theme-toggle");
  if (b){
    b.setAttribute("aria-label", THEME_LABEL[t]);
    b.title = THEME_LABEL[t];
    b.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">${THEME_ICON[t]}</svg>`;
  }
}
function cycleTheme(){
  if (themeLock()) return;
  const next = THEMES[(THEMES.indexOf(currentTheme()) + 1) % THEMES.length];
  try { localStorage.setItem("alfred-theme", next); } catch (e) {}
  applyTheme(next);
}
