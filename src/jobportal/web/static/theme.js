"use strict";
// Loaded in <head> as a plain external script (no defer) so the theme and density are on <html> BEFORE first paint.
// CSP allows 'self' scripts only, which is why this is a file and not an inline snippet.
//
//   window.JobsTheme.getTheme()            -> "system" (default) | "light" | "dark"   (what the owner chose)
//   window.JobsTheme.setTheme(v)           -> saves to localStorage, sets/removes <html data-theme>
//   window.JobsTheme.resolvedTheme()       -> "light" | "dark"              (what is actually shown)
//   window.JobsTheme.getDensity()          -> "comfortable" | "compact"
//   window.JobsTheme.setDensity(v)         -> saves, sets <html data-density="compact"> (removed for comfortable)
//   window.JobsTheme.onChange(cb)          -> cb({theme, density}) after any change (also from another tab); returns off()
(function () {
  const root = document.documentElement;
  const KEY_THEME = "jobs.theme";
  const KEY_DENSITY = "jobs.density";
  const listeners = [];

  function read(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function write(key, value) {
    try {
      if (value) window.localStorage.setItem(key, value);
      else window.localStorage.removeItem(key);
    } catch (e) { /* storage blocked: the choice just lasts for this page */ }
  }
  const normTheme = (v) => (v === "light" || v === "dark" ? v : "system");   // the default follows the operating system
  const normDensity = (v) => (v === "compact" ? "compact" : "comfortable");

  let theme = normTheme(read(KEY_THEME));
  let density = normDensity(read(KEY_DENSITY));

  function apply() {
    root.setAttribute("data-theme", theme);
    if (density === "compact") root.setAttribute("data-density", "compact");
    else root.removeAttribute("data-density");
  }
  function emit() {
    for (const cb of listeners.slice()) {
      try { cb({ theme, density }); } catch (e) { /* a broken listener must not stop the others */ }
    }
  }

  apply();

  window.JobsTheme = {
    getTheme: () => theme,
    setTheme(value) {
      const next = normTheme(value);
      const change = () => {
        theme = next;
        write(KEY_THEME, theme === "system" ? "" : theme);
        apply();
        emit();
      };
      const calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (calm) change();
      else if (document.startViewTransition) document.startViewTransition(change);       // whole page crossfades
      else {
        root.classList.add("theme-switching");
        change();
        setTimeout(() => root.classList.remove("theme-switching"), 250);
      }
    },
    resolvedTheme() {
      if (theme !== "system") return theme;
      return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    },
    getDensity: () => density,
    setDensity(value) {
      density = normDensity(value);
      write(KEY_DENSITY, density === "compact" ? "compact" : "");
      apply();
      emit();
    },
    onChange(cb) {
      listeners.push(cb);
      return () => {
        const i = listeners.indexOf(cb);
        if (i >= 0) listeners.splice(i, 1);
      };
    },
  };

  // Another tab changed the choice: follow it.
  window.addEventListener("storage", (ev) => {
    if (ev.key !== KEY_THEME && ev.key !== KEY_DENSITY) return;
    theme = normTheme(read(KEY_THEME));
    density = normDensity(read(KEY_DENSITY));
    apply();
    emit();
  });
})();
