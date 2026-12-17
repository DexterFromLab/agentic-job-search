/* Chart.js charts: <canvas data-chart="cfg-ID"> + <script type="application/json" id="cfg-ID">. */
(function () {
  "use strict";

  var PALETTE = ["#3b82f6", "#14b8a6", "#f59e0b", "#8b5cf6", "#f43f5e", "#64748b"];

  function cssVar(name, fallback) {
    var value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  }

  function withAlpha(hex, alpha) {
    var n = parseInt(hex.slice(1), 16);
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
  }

  function build(canvas) {
    var source = document.getElementById(canvas.dataset.chart);
    if (!source || canvas._chart) return;
    var spec = JSON.parse(source.textContent);
    var text = cssVar("--pico-muted-color", "#6b7280");
    var grid = cssVar("--pico-muted-border-color", "rgba(127,127,127,.25)");
    Chart.defaults.color = text;
    Chart.defaults.borderColor = grid;

    var isRadar = spec.type === "radar";
    var datasets = spec.datasets.map(function (ds, i) {
      var color = ds.color || PALETTE[i % PALETTE.length];
      return Object.assign(
        {
          backgroundColor: isRadar ? withAlpha(color, 0.2) : withAlpha(color, 0.8),
          borderColor: color,
          borderWidth: isRadar ? 2 : 0,
          borderRadius: isRadar ? 0 : 4,
          pointBackgroundColor: color,
          spanGaps: false
        },
        ds
      );
    });

    var valueTicks = { precision: spec.integer ? 0 : undefined };
    if (spec.percent) {
      valueTicks.callback = function (v) { return v + "%"; };
    }
    var options = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: datasets.length > 1 } }
    };
    if (isRadar) {
      options.scales = {
        r: {
          min: 0,
          max: 5,
          ticks: { stepSize: 1, backdropColor: "transparent" },
          grid: { color: grid },
          angleLines: { color: grid },
          pointLabels: { color: text, font: { size: 12 } }
        }
      };
    } else {
      var valueAxis = { beginAtZero: true, ticks: valueTicks, grid: { color: grid } };
      if (spec.percent) valueAxis.max = 100;
      var categoryAxis = { grid: { display: false } };
      if (spec.horizontal) {
        options.indexAxis = "y";
        options.scales = { x: valueAxis, y: categoryAxis };
      } else {
        options.scales = { x: categoryAxis, y: valueAxis };
      }
    }
    canvas._chart = new Chart(canvas, {
      type: spec.type,
      data: { labels: spec.labels, datasets: datasets },
      options: options
    });
  }

  function init(root) {
    if (!window.Chart) return;
    root.querySelectorAll("canvas[data-chart]").forEach(build);
  }

  document.addEventListener("DOMContentLoaded", function () { init(document); });
  document.addEventListener("htmx:afterSwap", function (event) { init(event.target); });

  // "Copy" buttons: the text from the data-copy attribute goes to the clipboard.
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    var area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    document.body.removeChild(area);
    return Promise.resolve();
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-copy]");
    if (!button) return;
    var label = button.dataset.label || button.textContent;
    button.dataset.label = label;
    copyText(button.getAttribute("data-copy")).then(function () {
      button.textContent = "Copied ✓";
      setTimeout(function () { button.textContent = label; }, 1500);
    });
  });
})();
