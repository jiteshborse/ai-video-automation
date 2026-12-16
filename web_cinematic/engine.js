import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { buildCharacterRig, animateCharacterRig } from './characters.js';
import { buildEnvironmentSet, animateEnvironmentSet } from './environments.js';
import { updateCameraForScene, applyTransitionScrim } from './camera_director.js';
import { renderCaptionsOverlay } from './captions_overlay.js';

const state = {
  initialized: false,
  renderer: null,
  scene: null,
  camera: null,
  keyLight: null,
  fillLight: null,
  rimLight: null,
  ambientLight: null,
  envSets: new Map(),
  characterRigs: new Map(),
  project: null,
  timingPayload: null,
  captionCanvas: null,
  scrimEl: null,
  activeEnvId: null,
};

function setupThreeCore() {
  const glCanvas = document.getElementById('gl-canvas');
  const captionCanvas = document.getElementById('caption-overlay');
  const scrimEl = document.getElementById('transition-scrim');

  const w = Math.max(2, window.innerWidth || 540);
  const h = Math.max(2, window.innerHeight || 960);

  captionCanvas.width = w;
  captionCanvas.height = h;

  const renderer = new THREE.WebGLRenderer({
    canvas: glCanvas,
    antialias: true,
    powerPreference: 'high-performance',
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(1);
  renderer.setSize(w, h, false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#070b16');

  // Lightweight procedural IBL for realistic PBR metallic/roughness response
  const pmrem = new THREE.PMREMGenerator(renderer);
  const roomEnv = new RoomEnvironment();
  scene.environment = pmrem.fromScene(roomEnv, 0.04).texture;
  scene.environmentIntensity = 0.65;
  roomEnv.dispose();
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(44, w / h, 0.1, 160);
  camera.position.set(0, 2.0, 6.0);

  const ambientLight = new THREE.AmbientLight('#c7d2fe', 0.55);
  scene.add(ambientLight);

  const keyLight = new THREE.DirectionalLight('#fff4e0', 2.4);
  keyLight.position.set(4.5, 7.5, 5.2);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.width = 1024;
  keyLight.shadow.mapSize.height = 1024;
  keyLight.shadow.camera.near = 0.5;
  keyLight.shadow.camera.far = 28;
  keyLight.shadow.camera.left = -7;
  keyLight.shadow.camera.right = 7;
  keyLight.shadow.camera.top = 7;
  keyLight.shadow.camera.bottom = -7;
  keyLight.shadow.bias = -0.0008;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight('#38bdf8', 0.9);
  fillLight.position.set(-5.0, 3.2, 4.0);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight('#f59e0b', 1.8);
  rimLight.position.set(0.0, 4.5, -5.5);
  scene.add(rimLight);

  window.addEventListener('resize', () => {
    const nw = Math.max(2, window.innerWidth || 540);
    const nh = Math.max(2, window.innerHeight || 960);
    renderer.setSize(nw, nh, false);
    camera.aspect = nw / nh;
    camera.updateProjectionMatrix();
    captionCanvas.width = nw;
    captionCanvas.height = nh;
  });

  state.renderer = renderer;
  state.scene = scene;
  state.camera = camera;
  state.keyLight = keyLight;
  state.fillLight = fillLight;
  state.rimLight = rimLight;
  state.ambientLight = ambientLight;
  state.captionCanvas = captionCanvas;
  state.scrimEl = scrimEl;
  state.initialized = true;
}

function clearBuiltAssets() {
  for (const envRuntime of state.envSets.values()) {
    state.scene.remove(envRuntime.group);
  }
  state.envSets.clear();
  for (const rig of state.characterRigs.values()) {
    state.scene.remove(rig.root);
  }
  state.characterRigs.clear();
  state.activeEnvId = null;
}

function findSceneAt(tSeconds) {
  const scenes = (state.project && state.project.scenes) || [];
  if (!scenes.length) return null;
  for (const sc of scenes) {
    if (tSeconds >= Number(sc.start_s || 0) && tSeconds < Number(sc.end_s || 0)) {
      return sc;
    }
  }
  return scenes[scenes.length - 1];
}

function applyLighting(lightSpec, envSpec) {
  if (!lightSpec) return;
  state.keyLight.color.set(lightSpec.key_color || '#fff4e0');
  state.keyLight.intensity = Number(lightSpec.key_intensity ?? 2.4);
  state.fillLight.color.set(lightSpec.fill_color || '#38bdf8');
  state.fillLight.intensity = Number(lightSpec.fill_intensity ?? 0.85);
  state.rimLight.color.set(lightSpec.rim_color || '#f59e0b');
  state.rimLight.intensity = Number(lightSpec.rim_intensity ?? 1.8);
  state.ambientLight.intensity = Number(lightSpec.ambient_intensity ?? 0.55);

  if (envSpec) {
    state.scene.fog = new THREE.FogExp2(
      envSpec.fog_color || '#0b1324',
      Number(envSpec.fog_density ?? 0.025)
    );
  }
}

window.initCinematicShow = async function initCinematicShow(payload) {
  if (!state.initialized) {
    setupThreeCore();
  }
  clearBuiltAssets();

  const project = payload && payload.project ? payload.project : payload;
  const timingPayload = payload && payload.timing ? payload.timing : null;
  state.project = project;
  state.timingPayload = timingPayload;

  for (const envSpec of project.environments || []) {
    const built = buildEnvironmentSet(envSpec);
    built.group.visible = false;
    built.spec = envSpec;
    state.scene.add(built.group);
    state.envSets.set(envSpec.environment_id, built);
  }

  for (const charSpec of project.characters || []) {
    const rig = await buildCharacterRig(charSpec);
    rig.root.visible = false;
    state.scene.add(rig.root);
    state.characterRigs.set(charSpec.character_id, rig);
  }

  window.renderCinematicAt(0);
  return {
    ok: true,
    characters: state.characterRigs.size,
    environments: state.envSets.size,
    scenes: (project.scenes || []).length,
    webglRenderer: state.renderer.getContext().getParameter(state.renderer.getContext().RENDERER),
  };
};

window.renderCinematicAt = function renderCinematicAt(tSeconds) {
  if (!state.initialized || !state.project) {
    return { ok: false, error: 'Engine not initialized' };
  }
  const t = Math.max(0, Number(tSeconds || 0));
  const sceneItem = findSceneAt(t);
  if (!sceneItem) {
    return { ok: false, error: 'No scene found' };
  }

  const sceneStart = Number(sceneItem.start_s || 0);
  const sceneDur = Math.max(0.2, Number(sceneItem.duration || 3.0));
  const sceneLocalT = Math.max(0, t - sceneStart);
  const progress01 = Math.max(0, Math.min(1, sceneLocalT / sceneDur));

  // Toggle active environment
  let activeEnv = null;
  for (const [envId, envRuntime] of state.envSets.entries()) {
    const isActive = envId === sceneItem.environment_id;
    envRuntime.group.visible = isActive;
    if (isActive) {
      activeEnv = envRuntime;
    }
  }
  if (!activeEnv && state.envSets.size > 0) {
    activeEnv = state.envSets.values().next().value;
    activeEnv.group.visible = true;
  }

  if (activeEnv) {
    animateEnvironmentSet(activeEnv, t);
  }

  // Lighting & fog
  applyLighting(sceneItem.lighting, activeEnv ? activeEnv.spec : null);

  // Position & animate scene characters
  const visibleCharIds = new Set(sceneItem.characters || []);
  const actionMap = new Map();
  for (const act of sceneItem.actions || []) {
    actionMap.set(act.character_id, act);
    visibleCharIds.add(act.character_id);
  }

  for (const [charId, rig] of state.characterRigs.entries()) {
    const isVisible = visibleCharIds.has(charId);
    rig.root.visible = isVisible;
    if (!isVisible) continue;

    const beatAction = actionMap.get(charId) || {
      action: 'idle_breathe',
      position: [0, 0, 0],
      yaw_deg: 0,
    };

    const pos = beatAction.position || [0, 0, 0];
    let px = Number(pos[0] || 0);
    const py = Number(pos[1] || 0);
    let pz = Number(pos[2] || 0);

    // Subtle forward/side travel when walking or running
    if (beatAction.action === 'walk') {
      pz += Math.sin(progress01 * Math.PI - Math.PI / 2) * 0.45;
    } else if (beatAction.action === 'run') {
      pz += (progress01 - 0.5) * 1.15;
    }

    rig.root.position.set(px, py, pz);
    rig.root.rotation.y = ((Number(beatAction.yaw_deg || 0)) * Math.PI) / 180;

    animateCharacterRig(rig, beatAction.action || 'idle_breathe', t, sceneLocalT, sceneItem.beat_index || 0);
  }

  // Camera & transitions
  updateCameraForScene(state.camera, sceneItem.camera || {}, progress01, t);
  applyTransitionScrim(state.scrimEl, sceneItem, sceneLocalT);

  // Render 3D scene
  state.renderer.render(state.scene, state.camera);

  // Render mobile-safe karaoke subtitles
  renderCaptionsOverlay(
    state.captionCanvas,
    state.timingPayload,
    state.project,
    t,
    sceneItem
  );

  return {
    ok: true,
    t,
    sceneId: sceneItem.scene_id,
    progress01,
  };
};
