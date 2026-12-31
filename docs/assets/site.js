/* Landing page behaviour. Runs again after each instant navigation. */
(function () {
  var timers = [];

  function start() {
    timers.forEach(clearInterval);
    timers = [];
    var page = document.querySelector(".lp");
    if (!page) return;
    var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    page.querySelectorAll("[data-dots]").forEach(function (box) {
      if (box.childElementCount) return;
      for (var i = 0; i < Number(box.dataset.dots); i++) {
        var dot = document.createElement("i");
        dot.style.animationDelay = (i % 17) * 0.18 + "s";
        box.appendChild(dot);
      }
    });

    var copy = page.querySelector("[data-copy]");
    if (copy) {
      copy.onclick = function () {
        navigator.clipboard.writeText(copy.dataset.copy).then(function () {
          copy.querySelector("span").textContent = "copied";
        });
      };
    }

    var flow = page.querySelector("[data-flow]");
    if (flow) {
      var steps = Array.prototype.slice.call(flow.querySelectorAll("[data-step]"));
      var text = flow.querySelector(".lp-flow-text");
      var at = 0;
      var show = function (n) {
        at = n;
        steps.forEach(function (step, i) {
          step.classList.toggle("is-on", i === n);
          step.classList.toggle("is-done", i < n);
        });
        text.textContent = steps[n].dataset.text;
      };
      var play;
      steps.forEach(function (step, i) {
        step.onclick = function () { clearInterval(play); show(i); };
      });
      show(0);
      if (!still) {
        play = setInterval(function () { show((at + 1) % steps.length); }, 2800);
        timers.push(play);
      }
    }

    if (still || !("IntersectionObserver" in window)) return;
    page.classList.add("lp-animate"); // only now is anything hidden before it scrolls into view
    var seen = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        seen.unobserve(entry.target);
        entry.target.classList.add("is-in");
        entry.target.querySelectorAll("[data-count]").forEach(count);
      });
    }, { threshold: 0.15 });
    page.querySelectorAll("[data-reveal]").forEach(function (el) { seen.observe(el); });
  }

  function count(el) {
    var end = Number(el.dataset.count);
    var places = (el.dataset.count.split(".")[1] || "").length;
    var suffix = el.dataset.suffix || "";
    var began = null;
    function frame(now) {
      if (began === null) began = now;
      var part = Math.min((now - began) / 1200, 1);
      el.textContent = (end * (1 - Math.pow(1 - part, 3))).toFixed(places) + suffix;
      if (part < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  if (window.document$) window.document$.subscribe(start);
  else document.addEventListener("DOMContentLoaded", start);
})();
