// Runs before the first paint, so the wrong theme never shows. Browsers keep files in /assets for a year:
// give this file a new number when it changes.
(() => {
  let saved;
  try {
    saved = localStorage.getItem("theme");
  } catch {
    // Storage is blocked: follow the device.
  }
  const device = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = saved === "light" || saved === "dark" ? saved : device;
})();
