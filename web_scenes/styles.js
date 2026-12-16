// All 5 lightweight 2.5D/3D visual styles:
// Tall Tale 3D, Deep Dive 3D, Night File 3D, GeoGlobe Map 3D, ZackD X-Ray 3D.

window.StudioStyles = (() => {
  const STYLE_CONFIGS = {
    "Tall Tale 3D": {
      name: "Tall Tale 3D",
      skyTop: "#140E24",
      skyMid: "#2A1B3D",
      skyHorizon: "#5A3347",
      farSilhouette: "rgba(20, 12, 32, 0.72)",
      floorTop: "#241630",
      floorBottom: "#0E0916",
      gridAlpha: 0.16,
      cardFill: "rgba(24, 16, 36, 0.84)",
      badgeLabel: "TALL TALE 3D",
    },
    "Deep Dive 3D": {
      name: "Deep Dive 3D",
      skyTop: "#030816",
      skyMid: "#071630",
      skyHorizon: "#0D2B4E",
      farSilhouette: "rgba(6, 20, 44, 0.78)",
      floorTop: "#081C38",
      floorBottom: "#030814",
      gridAlpha: 0.24,
      cardFill: "rgba(8, 22, 46, 0.86)",
      badgeLabel: "DEEP DIVE 3D",
    },
    "Night File 3D": {
      name: "Night File 3D",
      skyTop: "#05060B",
      skyMid: "#0D111C",
      skyHorizon: "#192033",
      farSilhouette: "rgba(4, 6, 12, 0.88)",
      floorTop: "#0D111A",
      floorBottom: "#030408",
      gridAlpha: 0.12,
      cardFill: "rgba(10, 14, 24, 0.88)",
      badgeLabel: "NIGHT FILE 3D",
    },
    "GeoGlobe Map 3D": {
      name: "GeoGlobe Map 3D",
      skyTop: "#031019",
      skyMid: "#062130",
      skyHorizon: "#0B3B49",
      farSilhouette: "rgba(16, 185, 129, 0.22)",
      floorTop: "#06222E",
      floorBottom: "#020C12",
      gridAlpha: 0.20,
      cardFill: "rgba(6, 26, 36, 0.88)",
      badgeLabel: "GEOGLOBE MAP 3D",
    },
    "ZackD X-Ray 3D": {
      name: "ZackD X-Ray 3D",
      skyTop: "#061119",
      skyMid: "#0B202C",
      skyHorizon: "#133544",
      farSilhouette: "rgba(34, 211, 238, 0.14)",
      floorTop: "#0D2430",
      floorBottom: "#040C12",
      gridAlpha: 0.22,
      cardFill: "rgba(8, 24, 34, 0.88)",
      badgeLabel: "ZACKD X-RAY 3D",
    },
  };

  function getStyleConfig(styleName) {
    return STYLE_CONFIGS[styleName] || STYLE_CONFIGS["Tall Tale 3D"];
  }

  function drawStyleDecorations(ctx, styleCfg, t, accent, W, H) {
    ctx.save();
    if (styleCfg.name === "Deep Dive 3D") {
      for (let i = 0; i < 4; i++) {
        const bx = i % 2 === 0 ? 130 : W - 180;
        const by = 430 + i * 165 + Math.sin(t * 1.4 + i) * 14;
        const sz = 24 + (i % 2) * 8;
        ctx.strokeStyle = "rgba(56, 189, 248, 0.28)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(bx, by - sz);
        ctx.lineTo(bx + sz, by - sz * 0.4);
        ctx.lineTo(bx + sz, by + sz * 0.6);
        ctx.lineTo(bx, by + sz);
        ctx.lineTo(bx - sz, by + sz * 0.6);
        ctx.lineTo(bx - sz, by - sz * 0.4);
        ctx.closePath();
        ctx.stroke();
      }
      ctx.strokeStyle = "rgba(34, 211, 238, 0.45)";
      ctx.lineWidth = 3;
      const x1 = 76, x2 = W - 150, y1 = 365, y2 = 790, arm = 28;
      [[x1, y1, 1, 1], [x2, y1, -1, 1], [x1, y2, 1, -1], [x2, y2, -1, -1]].forEach(([cx, cy, dx, dy]) => {
        ctx.beginPath();
        ctx.moveTo(cx + arm * dx, cy);
        ctx.lineTo(cx, cy);
        ctx.lineTo(cx, cy + arm * dy);
        ctx.stroke();
      });
    } else if (styleCfg.name === "Night File 3D") {
      ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = 1.5;
      for (let i = 0; i < 28; i++) {
        const rx = ((i * 157 + t * 80) % (W + 120)) - 60;
        const ry = ((i * 239 + t * 520) % (H + 120)) - 60;
        ctx.beginPath();
        ctx.moveTo(rx, ry);
        ctx.lineTo(rx - 10, ry + 32);
        ctx.stroke();
      }
      ctx.strokeStyle = "rgba(251, 113, 133, 0.22)";
      ctx.lineWidth = 2;
      ctx.strokeRect(42, 62, W - 84, H - 124);
    } else if (styleCfg.name === "GeoGlobe Map 3D") {
      // Cartographic lat/lon graticule & compass rose in upper-right safe margin
      ctx.strokeStyle = "rgba(52, 211, 153, 0.14)";
      ctx.lineWidth = 1.5;
      for (let x = 90; x < W; x += 150) {
        ctx.beginPath();
        ctx.moveTo(x, 150);
        ctx.lineTo(x, H * 0.56);
        ctx.stroke();
      }
      for (let y = 210; y < H * 0.56; y += 130) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      // Subtle animated compass ring
      const rx = W - 155;
      const ry = 240;
      ctx.strokeStyle = "rgba(16, 185, 129, 0.40)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(rx, ry, 34, 0, Math.PI * 2);
      ctx.stroke();
      ctx.save();
      ctx.translate(rx, ry);
      ctx.rotate(Math.sin(t * 0.6) * 0.18);
      ctx.fillStyle = "#10B981";
      ctx.beginPath();
      ctx.moveTo(0, -24);
      ctx.lineTo(7, 4);
      ctx.lineTo(-7, 4);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    } else if (styleCfg.name === "ZackD X-Ray 3D") {
      // Clinical horizontal scanline sweep & bio-telemetry tick marks
      const scanY = 340 + ((t * 170) % 460);
      const grad = ctx.createLinearGradient(0, scanY - 26, 0, scanY + 26);
      grad.addColorStop(0, "rgba(34, 211, 238, 0)");
      grad.addColorStop(0.5, "rgba(34, 211, 238, 0.16)");
      grad.addColorStop(1, "rgba(34, 211, 238, 0)");
      ctx.fillStyle = grad;
      ctx.fillRect(60, scanY - 26, W - 180, 52);

      // Calibration ticks along left edge
      ctx.strokeStyle = "rgba(34, 211, 238, 0.30)";
      ctx.lineWidth = 2;
      for (let y = 370; y <= 780; y += 26) {
        ctx.beginPath();
        ctx.moveTo(64, y);
        ctx.lineTo(y % 52 === 0 ? 88 : 76, y);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  return { STYLE_CONFIGS, getStyleConfig, drawStyleDecorations };
})();
