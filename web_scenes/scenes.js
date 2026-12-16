// Deterministic 2.5D layered scene + motion graphics compositor at 1080x1920.

window.SceneRenderer = (() => {
  const { easeOutCubic, clamp01 } = window.CameraFX;
  const {
    hexToRgba,
    inferEnvironment,
    parseCharacterSpec,
    drawParallaxEnvironment,
    drawCharacterRig,
    drawMovingObjects,
    drawLightingFX,
  } = window.StudioAssets;

  function drawPulseOrbit(ctx, scene, t, lt, prog, palette, W, stageY) {
    const cx = W * 0.5;
    const enter = easeOutCubic(Math.min(1, lt / 0.55));
    const val = scene.metric_from + (scene.metric_to - scene.metric_from) * easeOutCubic(Math.min(1, prog * 1.2));

    ctx.save();
    for (let r = 1; r <= 3; r++) {
      const rad = (86 + r * 58) * enter;
      ctx.strokeStyle = hexToRgba(r % 2 === 0 ? palette.secondary : scene.accent_color, 0.35 / r + 0.18);
      ctx.lineWidth = 4;
      ctx.setLineDash(r === 2 ? [16, 12] : []);
      ctx.beginPath();
      ctx.arc(cx, stageY, rad, t * (r % 2 === 0 ? -0.6 : 0.8), t * (r % 2 === 0 ? -0.6 : 0.8) + Math.PI * 1.75);
      ctx.stroke();
      ctx.setLineDash([]);

      const angle = t * (0.9 + r * 0.45) + r * 2.1;
      const nx = cx + Math.cos(angle) * rad;
      const ny = stageY + Math.sin(angle) * rad;
      ctx.fillStyle = r === 1 ? "#FFE600" : palette.primary;
      ctx.beginPath();
      ctx.arc(nx, ny, 10, 0, Math.PI * 2);
      ctx.fill();
    }

    const pulse = 1 + 0.05 * Math.sin(t * 5.0);
    const coreGrad = ctx.createRadialGradient(cx, stageY, 8, cx, stageY, 96 * pulse);
    coreGrad.addColorStop(0, hexToRgba(scene.accent_color, 0.92));
    coreGrad.addColorStop(1, hexToRgba(palette.secondary, 0.18));
    ctx.fillStyle = coreGrad;
    ctx.beginPath();
    ctx.arc(cx, stageY, 90 * pulse * enter, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = palette.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `900 58px "Segoe UI", sans-serif`;
    const disp = Number.isInteger(scene.metric_to) ? Math.round(val).toLocaleString() : val.toFixed(1);
    ctx.fillText(`${disp}${scene.metric_unit ? " " + scene.metric_unit : ""}`, cx, stageY);
    ctx.restore();
  }

  function drawNetworkNodes(ctx, scene, t, lt, prog, palette, W, stageY) {
    const cx = W * 0.5;
    const enter = easeOutCubic(Math.min(1, lt / 0.5));
    const count = 6;
    const nodes = [{ x: cx, y: stageY, r: 26 }];
    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2 + t * 0.25;
      const dist = (155 + (i % 2) * 55) * enter;
      nodes.push({ x: cx + Math.cos(a) * dist, y: stageY + Math.sin(a) * dist * 0.72, r: 16 });
    }

    ctx.save();
    for (let i = 1; i < nodes.length; i++) {
      const a = nodes[0];
      const b = nodes[i];
      const next = nodes[1 + (i % count)];
      ctx.strokeStyle = hexToRgba(scene.accent_color, 0.48);
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.lineTo(next.x, next.y);
      ctx.stroke();

      const pt = (t * 1.15 + i * 0.23) % 1.0;
      ctx.fillStyle = "#FFE600";
      ctx.beginPath();
      ctx.arc(a.x + (b.x - a.x) * pt, a.y + (b.y - a.y) * pt, 6, 0, Math.PI * 2);
      ctx.fill();
    }

    nodes.forEach((nd, idx) => {
      ctx.fillStyle = idx === 0 ? scene.accent_color : palette.surface;
      ctx.strokeStyle = idx === 0 ? "#FFE600" : palette.secondary;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(nd.x, nd.y, nd.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    });
    ctx.restore();
  }

  function drawWaveSignal(ctx, scene, t, lt, prog, palette, W, stageY) {
    const left = 110;
    const right = W - 150;
    const enter = easeOutCubic(Math.min(1, lt / 0.45));

    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,0.20)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(left, stageY);
    ctx.lineTo(right, stageY);
    ctx.stroke();

    const drawWave = (color, amp, freq, phase, width) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.beginPath();
      for (let x = left; x <= right; x += 6) {
        const nx = (x - left) / (right - left);
        const env = Math.sin(nx * Math.PI);
        const y = stageY + Math.sin(nx * Math.PI * freq + phase) * amp * env * enter;
        if (x === left) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    };

    drawWave(scene.accent_color, 108, 4.5, t * 5.2, 6);
    drawWave(palette.secondary, 80, 4.5, t * 5.2 + Math.PI * clamp01(prog * 1.25), 4.5);
    drawWave("#FFE600", 38 * (1 - clamp01(prog * 0.8)), 9.0, -t * 7.0, 2.8);
    ctx.restore();
  }

  function drawSplitCompare(ctx, scene, t, lt, prog, palette, styleCfg, W, stageY) {
    const enter = easeOutCubic(Math.min(1, lt / 0.45));
    const cardW = 340;
    const cardH = 300;
    const y = stageY - cardH / 2;
    const gap = 36;
    const leftX = W * 0.47 - cardW - gap / 2;
    const rightX = W * 0.47 + gap / 2;

    const drawCard = (x, label, val, color, slideDir) => {
      ctx.save();
      ctx.translate((1 - enter) * 65 * slideDir, 0);
      ctx.globalAlpha = enter;

      // 2.5D card drop shadow
      ctx.fillStyle = "rgba(0,0,0,0.45)";
      ctx.beginPath();
      ctx.roundRect(x + 8, y + 12, cardW, cardH, 26);
      ctx.fill();

      ctx.fillStyle = styleCfg.cardFill;
      ctx.strokeStyle = color;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, 26);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = color;
      ctx.font = `800 26px "Segoe UI", sans-serif`;
      ctx.textAlign = "center";
      ctx.fillText(label, x + cardW / 2, y + 62);

      ctx.fillStyle = palette.text;
      ctx.font = `900 78px "Segoe UI", sans-serif`;
      const numStr = Number.isInteger(val) ? Math.round(val).toString() : val.toFixed(1);
      ctx.fillText(`${numStr}${scene.metric_unit}`, x + cardW / 2, y + 168);

      const fillRatio = clamp01(Math.abs(val) / Math.max(1, Math.abs(scene.metric_from), Math.abs(scene.metric_to)));
      ctx.fillStyle = "rgba(255,255,255,0.14)";
      ctx.beginPath();
      ctx.roundRect(x + 36, y + 236, cardW - 72, 18, 9);
      ctx.fill();

      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.roundRect(x + 36, y + 236, (cardW - 72) * fillRatio * enter, 18, 9);
      ctx.fill();
      ctx.restore();
    };

    let leftLabel = "BEFORE";
    let rightLabel = "AFTER";
    if (scene.headline && scene.headline.includes(" VS ")) {
      const parts = scene.headline.split(" VS ");
      leftLabel = parts[0].trim();
      rightLabel = parts[1].trim();
    }
    drawCard(leftX, leftLabel, scene.metric_from, palette.secondary, -1);
    drawCard(rightX, rightLabel, scene.metric_to, scene.accent_color, 1);
  }

  function drawTimelineCounter(ctx, scene, t, lt, prog, palette, W, stageY) {
    const cx = W * 0.5;
    const p = easeOutCubic(Math.min(1, prog * 1.18));
    const curVal = scene.metric_from + (scene.metric_to - scene.metric_from) * p;
    const radius = 165;

    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,0.14)";
    ctx.lineWidth = 20;
    ctx.beginPath();
    ctx.arc(cx, stageY, radius, 0, Math.PI * 2);
    ctx.stroke();

    const startA = -Math.PI / 2;
    const endA = startA + Math.PI * 2 * Math.max(0.08, p);
    ctx.strokeStyle = scene.accent_color;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.arc(cx, stageY, radius, startA, endA);
    ctx.stroke();

    ctx.fillStyle = palette.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `900 84px "Segoe UI", sans-serif`;
    const disp = Number.isInteger(scene.metric_to) ? Math.round(curVal).toLocaleString() : curVal.toFixed(1);
    ctx.fillText(disp, cx, stageY - 10);

    if (scene.metric_unit) {
      ctx.fillStyle = "#FFE600";
      ctx.font = `800 32px "Segoe UI", sans-serif`;
      ctx.fillText(scene.metric_unit.toUpperCase(), cx, stageY + 54);
    }
    ctx.restore();
  }

  function drawBarRace(ctx, scene, t, lt, prog, palette, W, stageY) {
    const enter = easeOutCubic(Math.min(1, lt / 0.5));
    const bars = [
      { label: "BASELINE", pct: clamp01(scene.metric_from / 100 || 0.28), color: palette.secondary },
      { label: "PEAK IMPACT", pct: clamp01(scene.metric_to / 100 || 0.92), color: scene.accent_color },
      { label: "RATIO", pct: clamp01((scene.metric_from + scene.metric_to) / 220 || 0.64), color: "#FFE600" },
    ];

    const startX = 110;
    const maxW = W - 280;
    const startY = stageY - 120;
    const rowH = 98;

    ctx.save();
    bars.forEach((b, i) => {
      const y = startY + i * rowH;
      const barProg = easeOutCubic(clamp01((prog * 1.4) - i * 0.12)) * enter;
      ctx.fillStyle = palette.text;
      ctx.font = `800 24px "Segoe UI", sans-serif`;
      ctx.textAlign = "left";
      ctx.fillText(b.label, startX, y);

      ctx.fillStyle = "rgba(255,255,255,0.12)";
      ctx.beginPath();
      ctx.roundRect(startX, y + 14, maxW, 44, 14);
      ctx.fill();

      const fillW = Math.max(40, maxW * b.pct * barProg);
      ctx.fillStyle = b.color;
      ctx.beginPath();
      ctx.roundRect(startX, y + 14, fillW, 44, 14);
      ctx.fill();

      ctx.fillStyle = "#04070F";
      ctx.font = `900 24px "Segoe UI", sans-serif`;
      ctx.textAlign = "right";
      ctx.fillText(`${Math.round(b.pct * 100 * barProg)}%`, startX + fillW - 14, y + 43);
    });
    ctx.restore();
  }

  function drawSpotlightQuote(ctx, scene, t, lt, prog, palette, styleCfg, W, stageY) {
    const enter = easeOutCubic(Math.min(1, lt / 0.5));
    const cardW = W - 240;
    const cardH = 300;
    const x = 90;
    const y = stageY - cardH / 2;

    ctx.save();
    ctx.globalAlpha = enter;
    ctx.fillStyle = "rgba(0,0,0,0.45)";
    ctx.beginPath();
    ctx.roundRect(x + 10, y + 14, cardW, cardH, 30);
    ctx.fill();

    ctx.fillStyle = styleCfg.cardFill;
    ctx.strokeStyle = scene.accent_color;
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.roundRect(x, y, cardW, cardH, 30);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#FFE600";
    ctx.beginPath();
    ctx.roundRect(x + cardW / 2 - 110 * enter, y + 44, 220 * enter, 7, 4);
    ctx.fill();

    const words = (scene.narration || scene.narration_line || scene.headline).split(/\s+/);
    const lines = [];
    let cur = "";
    ctx.font = `700 36px "Segoe UI", sans-serif`;
    for (const w of words) {
      const test = cur ? `${cur} ${w}` : w;
      if (ctx.measureText(test).width > cardW - 90 && cur) {
        lines.push(cur);
        cur = w;
      } else {
        cur = test;
      }
    }
    if (cur) lines.push(cur);

    ctx.fillStyle = palette.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const lineH = 48;
    const startY = y + cardH / 2 - ((lines.length - 1) * lineH) / 2 + 12;
    lines.forEach((ln, idx) => {
      ctx.fillText(ln, x + cardW / 2, startY + idx * lineH);
    });
    ctx.restore();
  }

  function drawGeoMapRoute(ctx, scene, t, lt, prog, palette, styleCfg, W, stageY) {
    const enter = easeOutCubic(Math.min(1, lt / 0.45));
    const mapW = W - 220;
    const mapH = 340;
    const mx = 80;
    const my = stageY - mapH / 2;

    ctx.save();
    ctx.globalAlpha = enter;
    // Map card with 2.5D shadow
    ctx.fillStyle = "rgba(0, 0, 0, 0.48)";
    ctx.beginPath();
    ctx.roundRect(mx + 10, my + 12, mapW, mapH, 28);
    ctx.fill();

    ctx.fillStyle = styleCfg.cardFill;
    ctx.strokeStyle = scene.accent_color;
    ctx.lineWidth = 3.5;
    ctx.beginPath();
    ctx.roundRect(mx, my, mapW, mapH, 28);
    ctx.fill();
    ctx.stroke();

    // Clip to map card & render stylized vector continents
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(mx, my, mapW, mapH, 28);
    ctx.clip();

    // Subtle topographic ocean rings
    ctx.strokeStyle = hexToRgba(scene.accent_color, 0.14);
    ctx.lineWidth = 1.5;
    for (let r = 80; r <= 420; r += 70) {
      ctx.beginPath();
      ctx.arc(mx + mapW * 0.5, my + mapH * 0.55, r, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Stylized landmass silhouettes
    ctx.fillStyle = hexToRgba(palette.primary, 0.24);
    ctx.strokeStyle = hexToRgba(palette.primary, 0.65);
    ctx.lineWidth = 2;
    const drawLand = (pts) => {
      ctx.beginPath();
      pts.forEach(([px, py], i) => {
        const x = mx + px * mapW;
        const y = my + py * mapH;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    };
    drawLand([[0.06, 0.22], [0.26, 0.16], [0.34, 0.34], [0.28, 0.54], [0.16, 0.68], [0.08, 0.45]]);
    drawLand([[0.58, 0.14], [0.88, 0.18], [0.94, 0.46], [0.80, 0.64], [0.64, 0.48], [0.56, 0.28]]);
    drawLand([[0.68, 0.68], [0.88, 0.68], [0.91, 0.88], [0.72, 0.90]]);

    // Animated geodesic trajectory arc between origin and target
    const p0 = { x: mx + mapW * 0.24, y: my + mapH * 0.42 };
    const p1 = { x: mx + mapW * 0.74, y: my + mapH * 0.44 };
    const ctrl = { x: mx + mapW * 0.49, y: my + mapH * 0.08 };

    ctx.strokeStyle = "rgba(255,255,255,0.22)";
    ctx.setLineDash([10, 10]);
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(p0.x, p0.y);
    ctx.quadraticCurveTo(ctrl.x, ctrl.y, p1.x, p1.y);
    ctx.stroke();
    ctx.setLineDash([]);

    // Active traveling beacon dot along quadratic curve
    const u = easeOutCubic(Math.min(1, prog * 1.15));
    const bx = (1 - u) * (1 - u) * p0.x + 2 * (1 - u) * u * ctrl.x + u * u * p1.x;
    const by = (1 - u) * (1 - u) * p0.y + 2 * (1 - u) * u * ctrl.y + u * u * p1.y;

    // Pulsing target rings
    const ping = ((t * 1.6) % 1);
    ctx.strokeStyle = hexToRgba("#FFE600", 1 - ping);
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(p1.x, p1.y, 12 + ping * 34, 0, Math.PI * 2);
    ctx.stroke();

    [p0, p1].forEach((pt, idx) => {
      ctx.fillStyle = idx === 0 ? scene.accent_color : "#FFE600";
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 11, 0, Math.PI * 2);
      ctx.fill();
    });

    ctx.fillStyle = "#FFFFFF";
    ctx.shadowColor = "#FFE600";
    ctx.shadowBlur = 14;
    ctx.beginPath();
    ctx.arc(bx, by, 9, 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;

    // Bottom metric strip inside map card
    const val = scene.metric_from + (scene.metric_to - scene.metric_from) * u;
    const disp = Number.isInteger(scene.metric_to) ? Math.round(val).toLocaleString() : val.toFixed(1);
    ctx.fillStyle = "rgba(2, 10, 16, 0.78)";
    ctx.beginPath();
    ctx.roundRect(mx + 24, my + mapH - 68, 250, 44, 12);
    ctx.fill();
    ctx.fillStyle = "#FFE600";
    ctx.font = `900 24px "Segoe UI", sans-serif`;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(`${disp}${scene.metric_unit ? " " + scene.metric_unit : ""}`, mx + 42, my + mapH - 46);

    ctx.restore();
    ctx.restore();
  }

  function drawXRayCutaway(ctx, scene, t, lt, prog, palette, styleCfg, W, stageY) {
    const enter = easeOutCubic(Math.min(1, lt / 0.45));
    const cx = W * 0.48;
    const radius = 175;
    const txt = `${scene.visual_description || ""} ${scene.headline || ""} ${scene.narration || ""}`.toLowerCase();

    ctx.save();
    ctx.globalAlpha = enter;

    // Outer X-Ray scanner housing
    ctx.fillStyle = "rgba(4, 14, 22, 0.90)";
    ctx.strokeStyle = "#22D3EE";
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.arc(cx, stageY, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Inner glow
    const glow = ctx.createRadialGradient(cx, stageY, 20, cx, stageY, radius);
    glow.addColorStop(0, "rgba(34, 211, 238, 0.20)");
    glow.addColorStop(1, "rgba(6, 18, 28, 0.0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, stageY, radius - 6, 0, Math.PI * 2);
    ctx.fill();

    // Anatomical / Physical Cutaway Diagram based on topic
    if (/brain|skull|sleep|rod|neuron|mind/.test(txt)) {
      // Stylized Skull + Brain Hemisphere Cutaway + stress highlight
      ctx.strokeStyle = "rgba(226, 232, 240, 0.55)";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(cx, stageY - 10, 96, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = "rgba(56, 189, 248, 0.25)";
      ctx.beginPath();
      ctx.ellipse(cx - 22, stageY - 14, 34, 48, -0.1, 0, Math.PI * 2);
      ctx.ellipse(cx + 22, stageY - 14, 34, 48, 0.1, 0, Math.PI * 2);
      ctx.fill();

      // Pulsing focal stress zone
      const pulse = 1 + 0.18 * Math.sin(t * 7.5);
      ctx.fillStyle = "rgba(251, 113, 133, 0.72)";
      ctx.beginPath();
      ctx.arc(cx + 16, stageY - 22, 18 * pulse, 0, Math.PI * 2);
      ctx.fill();
    } else if (/lung|dive|breath|nitrogen|blood|heart|pressure/.test(txt)) {
      // Ribcage + Lungs + Pressure Bubbles
      ctx.strokeStyle = "rgba(226, 232, 240, 0.45)";
      ctx.lineWidth = 4;
      for (let r = -2; r <= 2; r++) {
        ctx.beginPath();
        ctx.ellipse(cx, stageY + r * 26, 95 - Math.abs(r) * 10, 12, 0, 0, Math.PI);
        ctx.stroke();
      }
      const expand = 1 + 0.08 * Math.sin(t * 3.5);
      ctx.fillStyle = "rgba(251, 113, 133, 0.52)";
      ctx.beginPath();
      ctx.ellipse(cx - 38, stageY, 28 * expand, 58 * expand, 0.15, 0, Math.PI * 2);
      ctx.ellipse(cx + 38, stageY, 28 * expand, 58 * expand, -0.15, 0, Math.PI * 2);
      ctx.fill();

      // Rising nitrogen / blood bubbles
      for (let b = 0; b < 6; b++) {
        const by = stageY + 60 - ((t * 70 + b * 28) % 130);
        const bx = cx + Math.sin(b * 2.1 + t * 2) * 44;
        ctx.fillStyle = "#FFE600";
        ctx.beginPath();
        ctx.arc(bx, by, 5, 0, Math.PI * 2);
        ctx.fill();
      }
    } else {
      // Mechanical / Wave Stress Cutaway
      ctx.strokeStyle = "#22D3EE";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.roundRect(cx - 86, stageY - 64, 172, 128, 20);
      ctx.stroke();
      const stress = 0.3 + 0.7 * prog;
      ctx.fillStyle = "rgba(251, 113, 133, 0.55)";
      ctx.fillRect(cx - 72, stageY + 46 - stress * 92, 144, stress * 92);
    }

    // Sweeping X-Ray scan beam across lens
    const sweepY = stageY - radius + ((t * 190) % (radius * 2));
    const halfW = Math.sqrt(Math.max(0, radius * radius - (sweepY - stageY) * (sweepY - stageY)));
    if (halfW > 10) {
      ctx.strokeStyle = "#FFE600";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(cx - halfW, sweepY);
      ctx.lineTo(cx + halfW, sweepY);
      ctx.stroke();
    }

    // Readout pill
    const u = easeOutCubic(Math.min(1, prog * 1.15));
    const val = scene.metric_from + (scene.metric_to - scene.metric_from) * u;
    const disp = Number.isInteger(scene.metric_to) ? Math.round(val).toLocaleString() : val.toFixed(1);
    ctx.fillStyle = "#040B12";
    ctx.strokeStyle = "#22D3EE";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(cx - 82, stageY + radius - 26, 164, 46, 23);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#FFE600";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `900 28px "Segoe UI", sans-serif`;
    ctx.fillText(`${disp}${scene.metric_unit ? " " + scene.metric_unit : ""}`, cx, stageY + radius - 3);
    ctx.restore();
  }

  function drawHeaderHUD(ctx, scene, concept, styleCfg, t, totalDur, W) {
    const palette = concept.palette;
    ctx.save();
    // Safe-zone progress bar at top edge
    const progress = clamp01(t / Math.max(0.1, totalDur));
    ctx.fillStyle = "rgba(255,255,255,0.14)";
    ctx.fillRect(0, 0, W, 10);
    ctx.fillStyle = scene.accent_color;
    ctx.fillRect(0, 0, W * progress, 10);

    // Category + Visual Style badges inside top safe zone (y = 84..136)
    const catText = (concept.category || concept.pillar || "FACT").toUpperCase();
    ctx.font = `800 24px "Segoe UI", sans-serif`;
    const tw = ctx.measureText(catText).width;
    ctx.fillStyle = styleCfg.cardFill;
    ctx.strokeStyle = hexToRgba(scene.accent_color, 0.75);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(72, 86, tw + 44, 48, 24);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = scene.accent_color;
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.fillText(catText, 94, 110);

    // Style pill (kept left of right-side UI icons)
    ctx.font = `700 20px "Segoe UI", sans-serif`;
    const stText = styleCfg.badgeLabel;
    const stW = ctx.measureText(stText).width;
    ctx.fillStyle = "rgba(255,255,255,0.08)";
    ctx.beginPath();
    ctx.roundRect(W - 140 - stW - 36, 90, stW + 32, 40, 20);
    ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.75)";
    ctx.fillText(stText, W - 140 - stW - 20, 110);

    // Beat Headline + Sublabel in safe mobile viewing zone
    ctx.textAlign = "center";
    ctx.fillStyle = palette.text;
    ctx.font = `900 56px "Segoe UI", "Arial Black", sans-serif`;
    ctx.fillText(scene.headline, W * 0.48, 240);

    if (scene.sublabel) {
      ctx.fillStyle = "#FFE600";
      ctx.font = `800 28px "Segoe UI", sans-serif`;
      ctx.fillText(scene.sublabel, W * 0.48, 300);
    }
    ctx.restore();
  }

  function drawScene(ctx, payload, t, W, H) {
    const { concept, duration_s, captions } = payload;
    const scenes = concept.scenes || concept.storyboard;
    let scene = scenes[scenes.length - 1];
    for (let i = 0; i < scenes.length; i++) {
      if (t >= scenes[i].start_s && t < scenes[i].end_s) {
        scene = scenes[i];
        break;
      }
    }

    const lt = Math.max(0, t - scene.start_s);
    const dur = Math.max(0.25, scene.end_s - scene.start_s);
    const prog = clamp01(lt / dur);

    const styleCfg = window.StudioStyles.getStyleConfig(concept.visual_style || "Tall Tale 3D");
    const cam = window.CameraFX.getCameraTransform(scene.camera_motion, prog, lt);
    const envType = inferEnvironment(concept, scene);
    const charSpec = parseCharacterSpec(scene, concept);

    // 1. Multi-layer parallax 2.5D background environment
    drawParallaxEnvironment(ctx, envType, t, cam, styleCfg, scene.accent_color, W, H);
    window.StudioStyles.drawStyleDecorations(ctx, styleCfg, t, scene.accent_color, W, H);

    // 2. Camera-transformed midground stage: moving objects, motion graphics & articulated character
    ctx.save();
    ctx.translate(W / 2 + cam.tx, H / 2 + cam.ty);
    ctx.rotate(cam.rot);
    ctx.scale(cam.scale, cam.scale);
    ctx.translate(-W / 2, -H / 2);

    drawMovingObjects(ctx, envType, t, scene.accent_color, concept.palette, W, H);

    const motionStageY = 580;
    switch (scene.visual_template) {
      case "pulse_orbit":
        drawPulseOrbit(ctx, scene, t, lt, prog, concept.palette, W, motionStageY);
        break;
      case "network_nodes":
        drawNetworkNodes(ctx, scene, t, lt, prog, concept.palette, W, motionStageY);
        break;
      case "wave_signal":
        drawWaveSignal(ctx, scene, t, lt, prog, concept.palette, W, motionStageY);
        break;
      case "split_compare":
        drawSplitCompare(ctx, scene, t, lt, prog, concept.palette, styleCfg, W, motionStageY);
        break;
      case "timeline_counter":
        drawTimelineCounter(ctx, scene, t, lt, prog, concept.palette, W, motionStageY);
        break;
      case "bar_race":
        drawBarRace(ctx, scene, t, lt, prog, concept.palette, W, motionStageY);
        break;
      case "geo_map_route":
        drawGeoMapRoute(ctx, scene, t, lt, prog, concept.palette, styleCfg, W, motionStageY);
        break;
      case "xray_cutaway":
        drawXRayCutaway(ctx, scene, t, lt, prog, concept.palette, styleCfg, W, motionStageY);
        break;
      case "spotlight_quote":
      default:
        drawSpotlightQuote(ctx, scene, t, lt, prog, concept.palette, styleCfg, W, motionStageY);
        break;
    }

    // 2.5D Character acting on the diorama ground plane (y = 1090, above safe-zone captions!)
    drawCharacterRig(ctx, charSpec, t, lt, styleCfg, scene.accent_color, 1085);
    ctx.restore();

    // 3. Animated lighting overlay, safe-zone HUD, transition FX, and karaoke captions
    drawLightingFX(ctx, styleCfg, t, lt, scene.accent_color, W, H);
    drawHeaderHUD(ctx, scene, concept, styleCfg, t, duration_s, W);
    window.CameraFX.applyTransitionOverlay(ctx, scene.transition, lt, scene.accent_color, W, H);
    window.CaptionsFX.drawCaptions(ctx, captions, t, concept.palette, W, H);
  }

  return { drawScene };
})();
