/* Resize the embedded Trust Gate animation to its content using a postMessage from the frame. */
(function () {
  "use strict";
  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || data.type !== "skill-atlas-trust-gate" || typeof data.height !== "number") return;
    var frames = document.querySelectorAll("iframe[data-trust-gate]");
    for (var i = 0; i < frames.length; i++) {
      if (frames[i].contentWindow === event.source) {
        frames[i].style.height = Math.max(500, Math.min(2400, Math.ceil(data.height))) + "px";
      }
    }
  });
}());
