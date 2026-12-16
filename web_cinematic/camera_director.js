function easeInOutCubic(x) {
  const t = Math.max(0, Math.min(1, x));
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

export function updateCameraForScene(camera, camSpec, sceneProgress01, tGlobal) {
  const start = camSpec.start_pos || [0, 2.0, 5.8];
  const end = camSpec.end_pos || [0, 1.8, 4.2];
  const lookAt = camSpec.look_at || [0, 1.35, 0];

  let eased = easeInOutCubic(sceneProgress01);
  if (camSpec.movement === 'whip_pan') {
    eased = Math.pow(Math.min(1, Math.max(0, sceneProgress01)), 0.38);
  }

  let px = start[0] + (end[0] - start[0]) * eased;
  let py = start[1] + (end[1] - start[1]) * eased;
  let pz = start[2] + (end[2] - start[2]) * eased;

  // Apply continuous dynamic character/camera energy per CameraMovementType
  if (camSpec.movement === 'orbit_left' || camSpec.movement === 'orbit_right') {
    const sign = camSpec.movement === 'orbit_left' ? 1 : -1;
    const angle = sign * (eased - 0.5) * 0.55;
    const dx = px - lookAt[0];
    const dz = pz - lookAt[2];
    const cosA = Math.cos(angle);
    const sinA = Math.sin(angle);
    px = lookAt[0] + dx * cosA - dz * sinA;
    pz = lookAt[2] + dx * sinA + dz * cosA;
  } else if (camSpec.movement === 'crane_up') {
    py += eased * 0.55;
  } else if (camSpec.movement === 'crane_down') {
    py -= eased * 0.45;
  } else if (camSpec.movement === 'handheld_tension') {
    px += Math.sin(tGlobal * 4.3) * 0.055;
    py += Math.cos(tGlobal * 5.7) * 0.04;
  } else if (camSpec.movement !== 'static_locked') {
    // Subtle natural camera breathing so still frames never look dead
    px += Math.sin(tGlobal * 1.4) * 0.025;
    py += Math.cos(tGlobal * 1.1) * 0.02;
  }

  const targetFov = camSpec.fov || 44;
  if (Math.abs(camera.fov - targetFov) > 0.05) {
    camera.fov = targetFov;
    camera.updateProjectionMatrix();
  }

  camera.position.set(px, py, pz);
  camera.lookAt(lookAt[0] || 0, lookAt[1] || 1.35, lookAt[2] || 0);
}

export function applyTransitionScrim(scrimEl, scene, sceneLocalT) {
  if (!scrimEl || !scene) return;
  const dur = Math.max(0.5, Number(scene.duration || 3.0));
  const tr = scene.transition || 'crossfade';
  const fadeWindow = 0.18;

  if (tr === 'cut') {
    scrimEl.style.opacity = '0';
    return;
  }

  if (sceneLocalT < fadeWindow) {
    const amt = 1.0 - sceneLocalT / fadeWindow;
    scrimEl.style.background = tr === 'flash' ? '#ffffff' : '#05070d';
    scrimEl.style.opacity = String((amt * 0.65).toFixed(3));
  } else if (dur - sceneLocalT < 0.12) {
    const amt = (0.12 - (dur - sceneLocalT)) / 0.12;
    scrimEl.style.background = '#05070d';
    scrimEl.style.opacity = String(Math.max(0, amt * 0.35).toFixed(3));
  } else {
    scrimEl.style.opacity = '0';
  }
}
