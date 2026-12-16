// Reusable original 2.5D character rigs, parallax environments, moving objects, and lighting.

window.StudioAssets = (() => {
  function hexToRgba(hex, alpha) {
    const clean = (hex || "#38BDF8").replace("#", "");
    const num = parseInt(clean, 16);
    const r = (num >> 16) & 255;
    const g = (num >> 8) & 255;
    const b = num & 255;
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function inferEnvironment(concept, scene) {
    const txt = `${concept.category || ""} ${scene.visual_description || ""} ${scene.narration || ""}`.toLowerCase();
    if (/harbor|ship|sea|ocean|rip|wave|sailor|coast|water/.test(txt)) return "harbor_sea";
    if (/satellite|orbit|earth|gps|space|relativity|cosmic|planet/.test(txt)) return "cosmos_orbit";
    if (/wilderness|forest|pine|trail|hiker|shelter|camp|tree/.test(txt)) return "wilderness_forest";
    if (/boardroom|store|city|brick|factory|market|ceo|startup/.test(txt)) return "boardroom_city";
    return "lab_archival";
  }

  function parseCharacterSpec(scene, concept) {
    const txt = `${scene.character_actions || ""} ${scene.visual_description || ""}`.toLowerCase();
    let action = "stand";
    if (/point|highlight|show/.test(txt)) action = "point";
    else if (/walk|hurr|row|swim|streak|run/.test(txt)) action = "walk";
    else if (/inspect|scan|peer|stud|check|adjust|trac|look/.test(txt)) action = "inspect";
    else if (/duck|recoil|struggl|shield|react/.test(txt)) action = "react";
    else if (/mix|build|stack|snap|sweep|place|stamp/.test(txt)) action = "build";

    let prop = "none";
    if (/watch|clock/.test(txt)) prop = "watch";
    else if (/spyglass|telescope/.test(txt)) prop = "spyglass";
    else if (/beaker|flask|vial|mortar/.test(txt)) prop = "beaker";
    else if (/phone|map|tablet|stylus/.test(txt)) prop = "tablet";
    else if (/brick|box/.test(txt)) prop = "brick";
    else if (/codex|ledger|parchment|folder|blueprint/.test(txt)) prop = "ledger";
    else if (/compass|beacon/.test(txt)) prop = "compass";

    let outfitColor = concept.palette ? concept.palette.primary : "#38BDF8";
    if (/naval|captain|sailor/.test(txt)) outfitColor = "#60A5FA";
    else if (/scientist|researcher|chemist|engineer/.test(txt)) outfitColor = "#22D3EE";
    else if (/hiker|rescue/.test(txt)) outfitColor = "#10B981";
    else if (/sultan|senator|archivist/.test(txt)) outfitColor = "#F59E0B";

    // Vary stage composition horizontally across beats (staying inside safe mobile area)
    const slots = [250, 740, 290, 720, 260, 700];
    const stageX = slots[scene.beat_index % slots.length];
    const facing = stageX < 500 ? 1 : -1;

    return { action, prop, outfitColor, stageX, facing };
  }

  function drawParallaxEnvironment(ctx, envType, t, cam, styleCfg, accent, W, H) {
    const pxFar = cam.tx * 0.20;
    const pxMid = cam.tx * 0.55;
    const pyFar = cam.ty * 0.20;
    const horizonY = H * 0.56;

    // 1. Sky / Depth Backdrop
    const sky = ctx.createLinearGradient(0, 0, 0, horizonY + 140);
    sky.addColorStop(0, styleCfg.skyTop);
    sky.addColorStop(0.65, styleCfg.skyMid);
    sky.addColorStop(1, styleCfg.skyHorizon);
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, H);

    // 2. Far Layer (Sun / Moon / Nebula + Distant Silhouettes)
    ctx.save();
    ctx.translate(pxFar, pyFar);
    if (styleCfg.name === "Tall Tale 3D") {
      // Warm glowing sun orb with 2.5D atmospheric halo
      const sunX = W * 0.72;
      const sunY = H * 0.24;
      const halo = ctx.createRadialGradient(sunX, sunY, 20, sunX, sunY, 260);
      halo.addColorStop(0, "rgba(255, 224, 140, 0.45)");
      halo.addColorStop(1, "rgba(255, 180, 90, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(sunX, sunY, 260, 0, Math.PI * 2);
      ctx.fill();
    } else if (styleCfg.name === "Night File 3D") {
      // Moody crescent / cold moonlight
      ctx.fillStyle = "rgba(186, 230, 253, 0.14)";
      ctx.beginPath();
      ctx.arc(W * 0.76, H * 0.20, 72, 0, Math.PI * 2);
      ctx.fill();
    } else {
      // Deep Dive 3D subtle orbital halo
      const orb = ctx.createRadialGradient(W * 0.5, H * 0.36, 40, W * 0.5, H * 0.36, 440);
      orb.addColorStop(0, hexToRgba(accent, 0.22));
      orb.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = orb;
      ctx.fillRect(-100, 0, W + 200, H);
    }

    // Far environment silhouette band
    ctx.fillStyle = styleCfg.farSilhouette;
    if (envType === "wilderness_forest") {
      ctx.beginPath();
      ctx.moveTo(-120, horizonY);
      for (let x = -120; x <= W + 160; x += 65) {
        const peak = 55 + Math.sin(x * 0.025) * 35 + ((x % 130 === 0) ? 40 : 0);
        ctx.lineTo(x + 32, horizonY - peak);
        ctx.lineTo(x + 65, horizonY);
      }
      ctx.closePath();
      ctx.fill();
    } else if (envType === "boardroom_city") {
      for (let x = -80; x < W + 120; x += 84) {
        const bh = 90 + ((Math.abs(x * 17) % 140));
        ctx.fillRect(x, horizonY - bh, 68, bh);
      }
    } else if (envType === "harbor_sea") {
      ctx.beginPath();
      ctx.moveTo(-120, horizonY + 12);
      for (let x = -120; x <= W + 120; x += 24) {
        ctx.lineTo(x, horizonY - 12 + Math.sin(x * 0.02 + t * 1.6) * 14);
      }
      ctx.lineTo(W + 120, horizonY + 60);
      ctx.lineTo(-120, horizonY + 60);
      ctx.closePath();
      ctx.fill();
    } else if (envType === "cosmos_orbit") {
      // Starfield parallax
      for (let i = 0; i < 36; i++) {
        const sx = (i * 173 + t * 8) % (W + 80) - 40;
        const sy = (i * 97) % (horizonY - 40) + 40;
        ctx.fillStyle = `rgba(255,255,255,${0.25 + (i % 3) * 0.18})`;
        ctx.beginPath();
        ctx.arc(sx, sy, 1.5 + (i % 3), 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();

    // 3. Midground 2.5D Perspective Floor Stage (gives clear 3D diorama depth)
    ctx.save();
    ctx.translate(pxMid, 0);
    const floorGrad = ctx.createLinearGradient(0, horizonY, 0, H);
    floorGrad.addColorStop(0, styleCfg.floorTop);
    floorGrad.addColorStop(1, styleCfg.floorBottom);
    ctx.fillStyle = floorGrad;
    ctx.fillRect(-160, horizonY, W + 320, H - horizonY);

    // Perspective converging 3D grid lines on floor
    ctx.strokeStyle = hexToRgba(accent, styleCfg.gridAlpha);
    ctx.lineWidth = 2;
    const vanishX = W * 0.5;
    const vanishY = horizonY - 40;
    for (let i = -8; i <= 8; i++) {
      ctx.beginPath();
      ctx.moveTo(vanishX + i * 32, horizonY);
      ctx.lineTo(vanishX + i * 195, H);
      ctx.stroke();
    }
    for (let r = 0; r < 6; r++) {
      const k = Math.pow((r + ((t * 0.35) % 1)) / 6, 1.5);
      const y = horizonY + k * (H - horizonY);
      ctx.beginPath();
      ctx.moveTo(-160, y);
      ctx.lineTo(W + 160, y);
      ctx.stroke();
    }

    // Horizon rim glow line
    ctx.strokeStyle = hexToRgba(accent, 0.45);
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(-160, horizonY);
    ctx.lineTo(W + 160, horizonY);
    ctx.stroke();
    ctx.restore();
  }

  function drawProp(ctx, prop, accent) {
    if (prop === "none") return;
    ctx.save();
    if (prop === "watch" || prop === "compass") {
      ctx.fillStyle = "#FBBF24";
      ctx.strokeStyle = "#0F172A";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(0, 0, 15, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(0, -9);
      ctx.stroke();
    } else if (prop === "beaker") {
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.moveTo(-8, -16);
      ctx.lineTo(8, -16);
      ctx.lineTo(14, 12);
      ctx.lineTo(-14, 12);
      ctx.closePath();
      ctx.fill();
    } else if (prop === "tablet" || prop === "ledger") {
      ctx.fillStyle = prop === "tablet" ? "#38BDF8" : "#FDE68A";
      ctx.strokeStyle = "#0F172A";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.roundRect(-14, -18, 28, 36, 4);
      ctx.fill();
      ctx.stroke();
    } else if (prop === "spyglass") {
      ctx.fillStyle = "#F59E0B";
      ctx.fillRect(-4, -6, 34, 10);
    } else if (prop === "brick") {
      ctx.fillStyle = "#EF4444";
      ctx.fillRect(-15, -10, 30, 18);
      ctx.fillStyle = "#FCA5A5";
      ctx.fillRect(-10, -14, 7, 4);
      ctx.fillRect(3, -14, 7, 4);
    }
    ctx.restore();
  }

  function drawCharacterRig(ctx, spec, t, lt, styleCfg, accent, groundY) {
    const x = spec.stageX;
    const enter = Math.min(1, lt / 0.40);
    const ease = 1 - Math.pow(1 - enter, 3);
    const dir = spec.facing;

    // Animated kinematics per action
    const walkPhase = spec.action === "walk" ? Math.sin(t * 7.5) : Math.sin(t * 2.2) * 0.12;
    const bob = spec.action === "walk" ? Math.abs(Math.sin(t * 7.5)) * 7 : Math.sin(t * 2.6) * 3;
    const reactTilt = spec.action === "react" ? -0.18 * Math.sin(Math.min(1, lt * 2.5) * Math.PI) : 0;
    const pointAngle = spec.action === "point" ? -1.15 : spec.action === "inspect" ? -0.65 : 0.25 * walkPhase;

    ctx.save();
    ctx.globalAlpha = ease;
    ctx.translate(x + (1 - ease) * -60 * dir, groundY);

    // 2.5D Cast Shadow on diorama floor
    ctx.fillStyle = "rgba(0, 0, 0, 0.42)";
    ctx.beginPath();
    ctx.ellipse(0, 4, 48, 13, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.translate(0, -bob);
    ctx.scale(dir, 1);
    ctx.rotate(reactTilt);

    const suit = styleCfg.name === "Night File 3D" ? "#1E293B" : spec.outfitColor;
    const darkSuit = "#0F172A";
    const skin = styleCfg.name === "Night File 3D" ? "#94A3B8" : "#FCD5B5";

    // Back leg
    ctx.save();
    ctx.translate(-8, -58);
    ctx.rotate(-walkPhase * 0.45);
    ctx.fillStyle = darkSuit;
    ctx.beginPath();
    ctx.roundRect(-8, 0, 16, 58, 8);
    ctx.fill();
    ctx.restore();

    // Front leg
    ctx.save();
    ctx.translate(10, -58);
    ctx.rotate(walkPhase * 0.45);
    ctx.fillStyle = "#1E293B";
    ctx.beginPath();
    ctx.roundRect(-8, 0, 16, 58, 8);
    ctx.fill();
    ctx.restore();

    // Back arm
    ctx.save();
    ctx.translate(-14, -124);
    ctx.rotate(-walkPhase * 0.35 - 0.15);
    ctx.fillStyle = darkSuit;
    ctx.beginPath();
    ctx.roundRect(-7, 0, 14, 52, 7);
    ctx.fill();
    ctx.restore();

    // 2.5D Cel-Shaded Torso
    const torsoGrad = ctx.createLinearGradient(-22, -135, 24, -55);
    torsoGrad.addColorStop(0, suit);
    torsoGrad.addColorStop(1, darkSuit);
    ctx.fillStyle = torsoGrad;
    ctx.strokeStyle = hexToRgba(accent, 0.75);
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.roundRect(-22, -136, 44, 82, 16);
    ctx.fill();
    ctx.stroke();

    // Head with 2.5D rim lighting & blinking eyes
    ctx.save();
    ctx.translate(2, -164);
    ctx.fillStyle = skin;
    ctx.beginPath();
    ctx.arc(0, 0, 26, 0, Math.PI * 2);
    ctx.fill();

    // Stylized hair / silhouette cap
    ctx.fillStyle = "#0F172A";
    ctx.beginPath();
    ctx.arc(-2, -6, 26, Math.PI * 0.92, Math.PI * 2.08);
    ctx.fill();

    // Rim highlight on face edge
    ctx.strokeStyle = hexToRgba(accent, 0.8);
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(0, 0, 26, -0.7, 0.8);
    ctx.stroke();

    // Blink every ~3.2s
    const blink = (t % 3.2) > 3.07 ? 0.15 : 1.0;
    ctx.fillStyle = "#0F172A";
    ctx.beginPath();
    ctx.ellipse(11, -2, 3.2, 4.2 * blink, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // Front articulated arm + held prop
    ctx.save();
    ctx.translate(14, -124);
    ctx.rotate(pointAngle);
    ctx.fillStyle = suit;
    ctx.beginPath();
    ctx.roundRect(-7, 0, 14, 54, 7);
    ctx.fill();
    ctx.translate(0, 56);
    drawProp(ctx, spec.prop, accent);
    ctx.restore();

    ctx.restore();
  }

  function drawMovingObjects(ctx, envType, t, accent, palette, W, H) {
    ctx.save();
    if (envType === "cosmos_orbit") {
      // Sweeping orbital satellite craft across upper sky
      const x = ((t * 95) % (W + 160)) - 80;
      const y = 370 + Math.sin(t * 1.4) * 28;
      ctx.translate(x, y);
      ctx.fillStyle = "#E2E8F0";
      ctx.fillRect(-14, -8, 28, 16);
      ctx.fillStyle = accent;
      ctx.fillRect(-38, -5, 20, 10);
      ctx.fillRect(18, -5, 20, 10);
    } else if (envType === "harbor_sea") {
      // Drifting stylized ship silhouette along horizon
      const sx = W * 0.78 - ((t * 22) % 340);
      const sy = H * 0.555 + Math.sin(t * 2.0) * 5;
      ctx.translate(sx, sy);
      ctx.fillStyle = "#1E293B";
      ctx.beginPath();
      ctx.moveTo(-45, 0);
      ctx.lineTo(45, 0);
      ctx.lineTo(30, 18);
      ctx.lineTo(-32, 18);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = palette.text;
      ctx.beginPath();
      ctx.moveTo(-4, -4);
      ctx.lineTo(-4, -52);
      ctx.lineTo(26, -12);
      ctx.closePath();
      ctx.fill();
    } else {
      // Ambient 2.5D depth dust / energy motes
      for (let i = 0; i < 18; i++) {
        const px = ((i * 211 + t * (16 + (i % 4) * 8)) % (W + 60)) - 30;
        const py = ((i * 283 - t * (14 + (i % 5) * 6)) % (H + 60) + (H + 60)) % (H + 60) - 30;
        ctx.fillStyle = hexToRgba(i % 2 === 0 ? accent : palette.secondary, 0.24);
        ctx.beginPath();
        ctx.arc(px, py, 3 + (i % 3) * 2, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  function drawLightingFX(ctx, styleCfg, t, lt, accent, W, H) {
    ctx.save();
    if (styleCfg.name === "Tall Tale 3D") {
      // Warm diagonal volumetric sunbeam shafts
      const sweep = Math.sin(t * 0.7) * 45;
      const beam = ctx.createLinearGradient(W * 0.6 + sweep, 0, W * 0.2 + sweep, H * 0.75);
      beam.addColorStop(0, "rgba(255, 226, 150, 0.16)");
      beam.addColorStop(1, "rgba(255, 226, 150, 0.0)");
      ctx.fillStyle = beam;
      ctx.beginPath();
      ctx.moveTo(W * 0.45 + sweep, 0);
      ctx.lineTo(W * 0.95 + sweep, 0);
      ctx.lineTo(W * 0.45 + sweep, H * 0.85);
      ctx.lineTo(W * 0.05 + sweep, H * 0.85);
      ctx.closePath();
      ctx.fill();
    } else if (styleCfg.name === "Night File 3D") {
      // Sweeping investigative searchlight cone + balanced noir outer vignette
      const aimX = W * 0.5 + Math.sin(t * 1.1) * 240;
      const cone = ctx.createRadialGradient(aimX, H * 0.48, 80, aimX, H * 0.48, 620);
      cone.addColorStop(0, "rgba(186, 230, 253, 0.10)");
      cone.addColorStop(0.6, "rgba(15, 23, 42, 0.16)");
      cone.addColorStop(1, "rgba(2, 6, 23, 0.54)");
      ctx.fillStyle = cone;
      ctx.fillRect(0, 0, W, H);
    } else {
      // Deep Dive 3D subtle holographic scanner beam
      const scanY = ((t * 180) % (H * 0.75)) + 160;
      const scanGrad = ctx.createLinearGradient(0, scanY - 40, 0, scanY + 40);
      scanGrad.addColorStop(0, "rgba(0,0,0,0)");
      scanGrad.addColorStop(0.5, hexToRgba(accent, 0.14));
      scanGrad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = scanGrad;
      ctx.fillRect(0, scanY - 40, W, 80);
    }
    ctx.restore();
  }

  return {
    hexToRgba,
    inferEnvironment,
    parseCharacterSpec,
    drawParallaxEnvironment,
    drawCharacterRig,
    drawMovingObjects,
    drawLightingFX,
  };
})();
