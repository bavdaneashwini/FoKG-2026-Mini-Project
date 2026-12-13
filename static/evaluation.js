"use strict";

const cells = [...document.querySelectorAll(".matrix-cell")];
for (const cell of cells) {
  cell.addEventListener("click", () => {
    for (const other of cells) other.setAttribute("aria-pressed", String(other === cell));
    document.getElementById("matrix-detail").textContent = cell.dataset.detail;
    const link = document.getElementById("matrix-link");
    link.hidden = !cell.dataset.href;
    if (cell.dataset.href) link.href = cell.dataset.href;
  });
}

const canvas = document.getElementById("roc");
if (canvas) {
  const points = JSON.parse(document.getElementById("roc-points").textContent);
  const ctx = canvas.getContext("2d");
  function drawROC() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const scale = window.devicePixelRatio || 1;
    canvas.width = width * scale;
    canvas.height = height * scale;
    ctx.scale(scale, scale);
    const left = 46, right = width - 18, top = 14, bottom = height - 44;
    const X = value => left + value * (right - left);
    const Y = value => bottom - value * (bottom - top);
    ctx.lineWidth = 1;
    ctx.font = "11px system-ui";
    ctx.fillStyle = "#455971";
    ctx.strokeStyle = "#d9e3ef";
    for (const value of [0, .25, .5, .75, 1]) {
      ctx.beginPath();
      ctx.moveTo(X(value), top);
      ctx.lineTo(X(value), bottom);
      ctx.moveTo(left, Y(value));
      ctx.lineTo(right, Y(value));
      ctx.stroke();
      ctx.textAlign = "center";
      ctx.fillText(value, X(value), bottom + 15);
      ctx.textAlign = "right";
      ctx.fillText(value, left - 6, Y(value) + 4);
    }
    ctx.textAlign = "center";
    ctx.fillText("False-positive rate", (left + right) / 2, height - 7);
    ctx.save();
    ctx.translate(11, (top + bottom) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText("True-positive rate", 0, 0);
    ctx.restore();
    function series(pairs, color, line, pattern) {
      ctx.strokeStyle = color;
      ctx.lineWidth = line;
      ctx.setLineDash(pattern);
      ctx.beginPath();
      pairs.forEach(([x, y], index) => {
        if (index === 0) ctx.moveTo(X(x), Y(y));
        else ctx.lineTo(X(x), Y(y));
      });
      ctx.stroke();
    }
    series([[0, 0], [1, 1]], "#8193a6", 1, [4, 4]);
    series(points, "#2362af", 3, []);
    ctx.setLineDash([]);
  }
  if (ctx) {
    drawROC();
    new ResizeObserver(drawROC).observe(canvas);
  }
}
