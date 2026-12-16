// Deterministic camera motion and scene transition helpers.

window.CameraFX = (() => {
  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const easeOutCubic = (t) => 1 - Math.pow(1 - clamp01(t), 3);
  const easeInOutCubic = (t) => {
    const x = clamp01(t);
    return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
  };

  function getCameraTransform(motion, progress, lt) {
    const p = easeInOutCubic(progress);
    let scale = 1.0;
    let tx = 0;
    let ty = 0;
    let rot = 0;

    switch (motion) {
      case "zoom_in":
        scale = 1.0 + 0.10 * p;
        break;
      case "zoom_out":
        scale = 1.12 - 0.10 * p;
        break;
      case "pan_left":
        scale = 1.06;
        tx = 38 - 76 * p;
        break;
      case "pan_right":
        scale = 1.06;
        tx = -38 + 76 * p;
        break;
      case "dolly_push":
        scale = 0.96 + 0.13 * p;
        ty = 22 - 36 * p;
        break;
      case "impact_shake": {
        scale = 1.08 - 0.05 * easeOutCubic(progress);
        if (lt < 0.48) {
          const decay = Math.exp(-lt * 9.0);
          tx = Math.sin(lt * 72.0) * 18.0 * decay;
          ty = Math.cos(lt * 58.0) * 14.0 * decay;
          rot = Math.sin(lt * 64.0) * 0.012 * decay;
        }
        break;
      }
      default:
        scale = 1.0 + 0.05 * p;
    }
    return { scale, tx, ty, rot };
  }

  function applyTransitionOverlay(ctx, transition, lt, accentColor, W, H) {
    const dur = 0.32;
    if (lt >= dur) return;
    const k = 1 - easeOutCubic(lt / dur);

    if (transition === "flash") {
      ctx.save();
      ctx.fillStyle = accentColor;
      ctx.globalAlpha = 0.45 * k;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    } else if (transition === "crossfade") {
      ctx.save();
      ctx.fillStyle = "#04070F";
      ctx.globalAlpha = 0.55 * k;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    } else if (transition === "wipe_up") {
      ctx.save();
      ctx.fillStyle = accentColor;
      ctx.globalAlpha = 0.22 * k;
      ctx.fillRect(0, H * (1 - k), W, 14);
      ctx.restore();
    } else if (transition === "zoom_through") {
      ctx.save();
      ctx.strokeStyle = accentColor;
      ctx.lineWidth = 6;
      ctx.globalAlpha = 0.5 * k;
      ctx.beginPath();
      ctx.arc(W / 2, H / 2, (1 - k) * 900 + 80, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
  }

  return { clamp01, easeOutCubic, easeInOutCubic, getCameraTransform, applyTransitionOverlay };
})();
