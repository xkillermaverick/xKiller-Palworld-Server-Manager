/* Runs before anything is drawn, so nothing flashes: light or dark as this visitor chose it, and the loading screen only
 * once for each visit. */

try {
  const strLook = localStorage.getItem("look");
  if (strLook === "light" || strLook === "dark") document.documentElement.dataset.look = strLook;
  if (sessionStorage.getItem("been")) document.documentElement.dataset.been = "";
  sessionStorage.setItem("been", "1");
} catch {
  // Some browsers keep nothing in a private window. The website works without it.
}
