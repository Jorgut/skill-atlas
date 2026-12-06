/* Opt-in brand preview. No automatic animation or network requests on page load. */
(function () {
  "use strict";
  var preference = window.matchMedia("(prefers-reduced-motion: reduce)");
  document.querySelectorAll("[data-brand-preview]").forEach(function (panel) {
    var image = panel.querySelector("img"), button = panel.querySelector("button"), timer = null, playing = false, run = 0;
    var still = image.getAttribute("src"), animation = panel.getAttribute("data-animation");
    function stop() {
      clearTimeout(timer); timer = null; playing = false;
      image.onload = null; image.onerror = null; image.src = still;
      button.textContent = button.dataset.play;
      button.setAttribute("aria-pressed", "false");
    }
    function syncPreference() { if (preference.matches) stop(); button.disabled = preference.matches; }
    button.hidden = false;
    button.addEventListener("click", function () {
      if (playing) { stop(); return; }
      if (preference.matches) return;
      playing = true; button.textContent = button.dataset.stop;
      button.setAttribute("aria-pressed", "true");
      image.onload = function () { if (playing) timer = setTimeout(stop, 12000); };
      image.onerror = stop;
      image.src = animation + "?play=" + (++run);
    });
    if (preference.addEventListener) preference.addEventListener("change", syncPreference);
    else if (preference.addListener) preference.addListener(syncPreference);
    syncPreference();
  });
}());
