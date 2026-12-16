import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

function makeStdMaterial(color, roughness = 0.48, metalness = 0.12, extra = {}) {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(color),
    roughness,
    metalness,
    ...extra,
  });
}

function addAccessory(headGroup, spec, voxelMode = false) {
  const acc = spec.accessory || 'none';
  if (acc === 'none') return;

  if (acc === 'hard_hat') {
    const hatMat = makeStdMaterial('#facc15', 0.32, 0.18);
    const dome = new THREE.Mesh(
      voxelMode ? new THREE.BoxGeometry(0.46, 0.22, 0.48) : new THREE.SphereGeometry(0.24, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.56),
      hatMat
    );
    dome.position.y = voxelMode ? 0.21 : 0.08;
    dome.castShadow = true;
    const brim = new THREE.Mesh(
      voxelMode ? new THREE.BoxGeometry(0.52, 0.05, 0.54) : new THREE.CylinderGeometry(0.26, 0.27, 0.04, 20),
      hatMat
    );
    brim.position.y = voxelMode ? 0.11 : 0.07;
    brim.castShadow = true;
    headGroup.add(dome, brim);
  } else if (acc === 'captain_hat') {
    const navy = makeStdMaterial('#0f172a', 0.45, 0.15);
    const gold = makeStdMaterial('#fbbf24', 0.25, 0.72);
    const crown = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.21, 0.16, 18), navy);
    crown.position.y = 0.20;
    crown.castShadow = true;
    const band = new THREE.Mesh(new THREE.CylinderGeometry(0.215, 0.215, 0.05, 18), gold);
    band.position.y = 0.13;
    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.03, 0.18), navy);
    visor.position.set(0, 0.10, 0.18);
    visor.rotation.x = 0.18;
    headGroup.add(crown, band, visor);
  } else if (acc === 'glasses' || acc === 'visor') {
    const frameMat = makeStdMaterial(acc === 'visor' ? '#38bdf8' : '#111827', 0.2, 0.65, {
      emissive: new THREE.Color(acc === 'visor' ? '#0284c7' : '#000000'),
      emissiveIntensity: acc === 'visor' ? 0.8 : 0,
    });
    if (acc === 'visor') {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.11, 0.14), frameMat);
      bar.position.set(0, 0.03, 0.18);
      headGroup.add(bar);
    } else {
      const l = new THREE.Mesh(new THREE.TorusGeometry(0.068, 0.013, 8, 18), frameMat);
      l.position.set(-0.08, 0.02, 0.19);
      const r = new THREE.Mesh(new THREE.TorusGeometry(0.068, 0.013, 8, 18), frameMat);
      r.position.set(0.08, 0.02, 0.19);
      const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.015, 0.015), frameMat);
      bridge.position.set(0, 0.02, 0.195);
      headGroup.add(l, r, bridge);
    }
  }
}

function buildStylizedCharacter(spec) {
  const root = new THREE.Group();
  const bodyRoot = new THREE.Group();
  bodyRoot.position.y = 0.90; // Hip pivot at ~0.9m
  root.add(bodyRoot);

  const skinMat = makeStdMaterial(spec.skin_color || '#fcd5b5', spec.pbr_roughness ?? 0.48, 0.05);
  const outfitMain = makeStdMaterial(spec.outfit_primary || '#38bdf8', spec.pbr_roughness ?? 0.45, spec.pbr_metalness ?? 0.15);
  const outfitSub = makeStdMaterial(spec.outfit_secondary || '#0f172a', 0.6, 0.12);
  const hairMat = makeStdMaterial(spec.hair_color || '#1e293b', 0.72, 0.05);
  const eyeWhite = makeStdMaterial('#f8fafc', 0.25, 0.0);
  const pupilMat = makeStdMaterial('#090d16', 0.15, 0.1);

  const xray = spec.accessory === 'xray_core';
  const torsoMat = xray
    ? new THREE.MeshPhysicalMaterial({
        color: new THREE.Color('#38bdf8'),
        roughness: 0.15,
        metalness: 0.05,
        transmission: 0.45,
        transparent: true,
        opacity: 0.78,
        emissive: new THREE.Color('#0284c7'),
        emissiveIntensity: 0.45,
      })
    : outfitMain;

  // Pelvis & Torso
  const pelvis = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.19, 0.18, 14), outfitSub);
  pelvis.castShadow = true;
  bodyRoot.add(pelvis);

  const torsoPivot = new THREE.Group();
  torsoPivot.position.y = 0.09;
  bodyRoot.add(torsoPivot);

  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.18, 0.56, 16), torsoMat);
  torso.position.y = 0.28;
  torso.castShadow = true;
  torso.receiveShadow = true;
  torsoPivot.add(torso);

  if (xray) {
    const coreGlow = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.11, 1),
      makeStdMaterial('#fde047', 0.2, 0.2, { emissive: new THREE.Color('#f59e0b'), emissiveIntensity: 1.5 })
    );
    coreGlow.position.set(0, 0.34, 0.03);
    torsoPivot.add(coreGlow);
  }

  // Head
  const headPivot = new THREE.Group();
  headPivot.position.y = 0.62;
  torsoPivot.add(headPivot);

  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.12, 12), skinMat);
  neck.position.y = 0.03;
  headPivot.add(neck);

  const head = new THREE.Mesh(new THREE.SphereGeometry(0.20, 22, 18), skinMat);
  head.position.y = 0.23;
  head.scale.set(1.0, 1.08, 0.96);
  head.castShadow = true;
  headPivot.add(head);

  const hairCap = new THREE.Mesh(
    new THREE.SphereGeometry(0.208, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.55),
    hairMat
  );
  hairCap.position.y = 0.24;
  hairCap.rotation.x = -0.18;
  hairCap.castShadow = true;
  headPivot.add(hairCap);

  [-0.072, 0.072].forEach((ex) => {
    const ew = new THREE.Mesh(new THREE.SphereGeometry(0.038, 12, 10), eyeWhite);
    ew.position.set(ex, 0.24, 0.172);
    const ep = new THREE.Mesh(new THREE.SphereGeometry(0.02, 10, 8), pupilMat);
    ep.position.set(ex, 0.24, 0.198);
    headPivot.add(ew, ep);
  });

  const accAnchor = new THREE.Group();
  accAnchor.position.y = 0.23;
  headPivot.add(accAnchor);
  addAccessory(accAnchor, spec, false);

  // Articulated Arms
  function makeArm(side) {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.29, 0.51, 0);
    torsoPivot.add(shoulder);

    const upper = new THREE.Mesh(new THREE.CapsuleGeometry(0.062, 0.24, 6, 12), outfitMain);
    upper.position.y = -0.15;
    upper.castShadow = true;
    shoulder.add(upper);

    const elbow = new THREE.Group();
    elbow.position.y = -0.30;
    shoulder.add(elbow);

    const lower = new THREE.Mesh(new THREE.CapsuleGeometry(0.052, 0.22, 6, 12), skinMat);
    lower.position.y = -0.14;
    lower.castShadow = true;
    elbow.add(lower);

    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.062, 12, 10), skinMat);
    hand.position.y = -0.29;
    hand.castShadow = true;
    elbow.add(hand);

    return { shoulder, elbow };
  }

  // Articulated Legs
  function makeLeg(side) {
    const hip = new THREE.Group();
    hip.position.set(side * 0.11, -0.04, 0);
    bodyRoot.add(hip);

    const thigh = new THREE.Mesh(new THREE.CapsuleGeometry(0.075, 0.30, 6, 12), outfitSub);
    thigh.position.y = -0.20;
    thigh.castShadow = true;
    hip.add(thigh);

    const knee = new THREE.Group();
    knee.position.y = -0.41;
    hip.add(knee);

    const shin = new THREE.Mesh(new THREE.CapsuleGeometry(0.062, 0.30, 6, 12), outfitSub);
    shin.position.y = -0.19;
    shin.castShadow = true;
    knee.add(shin);

    const boot = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.09, 0.22), hairMat);
    boot.position.set(0, -0.40, 0.04);
    boot.castShadow = true;
    knee.add(boot);

    return { hip, knee };
  }

  const leftArm = makeArm(-1);
  const rightArm = makeArm(1);
  const leftLeg = makeLeg(-1);
  const rightLeg = makeLeg(1);

  return {
    root,
    bodyRoot,
    torsoPivot,
    headPivot,
    leftArm,
    rightArm,
    leftLeg,
    rightLeg,
    archetype: 'cinematic_stylized',
    baseHeight: spec.height_m || 1.75,
  };
}

function buildStickman3D(spec) {
  // Ricks Clips inspired 3D-hybrid expressive stickman rig
  const root = new THREE.Group();
  const bodyRoot = new THREE.Group();
  bodyRoot.position.y = 0.88;
  root.add(bodyRoot);

  const stickMat = makeStdMaterial('#e2e8f0', 0.32, 0.12);
  const outlineDark = makeStdMaterial('#0f172a', 0.55, 0.2);
  const accentMat = makeStdMaterial(spec.outfit_primary || '#38bdf8', 0.35, 0.25, {
    emissive: new THREE.Color(spec.outfit_primary || '#38bdf8'),
    emissiveIntensity: 0.18,
  });

  const torsoPivot = new THREE.Group();
  bodyRoot.add(torsoPivot);

  const spine = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.58, 12), stickMat);
  spine.position.y = 0.29;
  spine.castShadow = true;
  torsoPivot.add(spine);

  // Expressive scarf/collar for color silhouette readability
  const sash = new THREE.Mesh(new THREE.TorusGeometry(0.11, 0.04, 10, 18), accentMat);
  sash.position.y = 0.55;
  sash.rotation.x = Math.PI / 2;
  torsoPivot.add(sash);

  const headPivot = new THREE.Group();
  headPivot.position.y = 0.62;
  torsoPivot.add(headPivot);

  const head = new THREE.Mesh(new THREE.SphereGeometry(0.24, 24, 20), stickMat);
  head.position.y = 0.23;
  head.castShadow = true;
  headPivot.add(head);

  // Bold expressive comic-3D eyes
  [-0.08, 0.08].forEach((ex) => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.038, 10, 10), outlineDark);
    eye.position.set(ex, 0.25, 0.22);
    eye.scale.set(0.85, 1.35, 0.5);
    headPivot.add(eye);
  });

  const accAnchor = new THREE.Group();
  accAnchor.position.y = 0.23;
  headPivot.add(accAnchor);
  addAccessory(accAnchor, spec, false);

  function makeLimb(parent, x, y, len, isLeg) {
    const j1 = new THREE.Group();
    j1.position.set(x, y, 0);
    parent.add(j1);

    const seg1 = new THREE.Mesh(new THREE.CylinderGeometry(0.042, 0.042, len * 0.48, 10), stickMat);
    seg1.position.y = -len * 0.24;
    seg1.castShadow = true;
    j1.add(seg1);

    const j2 = new THREE.Group();
    j2.position.y = -len * 0.48;
    j1.add(j2);

    const seg2 = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.038, len * 0.48, 10), stickMat);
    seg2.position.y = -len * 0.24;
    seg2.castShadow = true;
    j2.add(seg2);

    const tip = new THREE.Mesh(
      isLeg ? new THREE.BoxGeometry(0.12, 0.07, 0.22) : new THREE.SphereGeometry(0.065, 12, 10),
      isLeg ? outlineDark : accentMat
    );
    tip.position.set(0, -len * 0.50, isLeg ? 0.05 : 0);
    tip.castShadow = true;
    j2.add(tip);

    return isLeg ? { hip: j1, knee: j2 } : { shoulder: j1, elbow: j2 };
  }

  return {
    root,
    bodyRoot,
    torsoPivot,
    headPivot,
    leftArm: makeLimb(torsoPivot, -0.14, 0.54, 0.62, false),
    rightArm: makeLimb(torsoPivot, 0.14, 0.54, 0.62, false),
    leftLeg: makeLimb(bodyRoot, -0.09, 0.0, 0.84, true),
    rightLeg: makeLimb(bodyRoot, 0.09, 0.0, 0.84, true),
    archetype: 'stickman_3d',
    baseHeight: spec.height_m || 1.75,
  };
}

function buildVoxelCharacter(spec) {
  // Pixelate Past inspired crisp 3D voxel-art character rig
  const root = new THREE.Group();
  const bodyRoot = new THREE.Group();
  bodyRoot.position.y = 0.82;
  root.add(bodyRoot);

  const skinMat = makeStdMaterial(spec.skin_color || '#fcd5b5', 0.65, 0.05);
  const outfitMain = makeStdMaterial(spec.outfit_primary || '#f59e0b', 0.58, 0.1);
  const outfitSub = makeStdMaterial(spec.outfit_secondary || '#1e293b', 0.7, 0.08);
  const hairMat = makeStdMaterial(spec.hair_color || '#1f2937', 0.78, 0.04);
  const eyeMat = makeStdMaterial('#020617', 0.2, 0.1);

  const torsoPivot = new THREE.Group();
  bodyRoot.add(torsoPivot);

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.56, 0.26), outfitMain);
  torso.position.y = 0.28;
  torso.castShadow = true;
  torso.receiveShadow = true;
  torsoPivot.add(torso);

  const headPivot = new THREE.Group();
  headPivot.position.y = 0.58;
  torsoPivot.add(headPivot);

  const head = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.42, 0.42), skinMat);
  head.position.y = 0.21;
  head.castShadow = true;
  headPivot.add(head);

  const hairTop = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.14, 0.45), hairMat);
  hairTop.position.set(0, 0.39, -0.01);
  hairTop.castShadow = true;
  headPivot.add(hairTop);

  [-0.10, 0.10].forEach((ex) => {
    const eye = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.07, 0.03), eyeMat);
    eye.position.set(ex, 0.21, 0.21);
    headPivot.add(eye);
  });

  const accAnchor = new THREE.Group();
  accAnchor.position.y = 0.21;
  headPivot.add(accAnchor);
  addAccessory(accAnchor, spec, true);

  function makeVoxelArm(side) {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.32, 0.52, 0);
    torsoPivot.add(shoulder);

    const arm = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.52, 0.16), outfitMain);
    arm.position.y = -0.25;
    arm.castShadow = true;
    shoulder.add(arm);

    const elbow = new THREE.Group();
    elbow.position.y = -0.28;
    shoulder.add(elbow);
    return { shoulder, elbow };
  }

  function makeVoxelLeg(side) {
    const hip = new THREE.Group();
    hip.position.set(side * 0.12, 0.0, 0);
    bodyRoot.add(hip);

    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.80, 0.20), outfitSub);
    leg.position.y = -0.40;
    leg.castShadow = true;
    hip.add(leg);

    const knee = new THREE.Group();
    knee.position.y = -0.40;
    hip.add(knee);
    return { hip, knee };
  }

  return {
    root,
    bodyRoot,
    torsoPivot,
    headPivot,
    leftArm: makeVoxelArm(-1),
    rightArm: makeVoxelArm(1),
    leftLeg: makeVoxelLeg(-1),
    rightLeg: makeVoxelLeg(1),
    archetype: 'voxel_pixel',
    baseHeight: spec.height_m || 1.75,
  };
}

export async function buildCharacterRig(spec) {
  if (spec.archetype === 'glb_custom' && spec.glb_path) {
    try {
      const loader = new GLTFLoader();
      const gltf = await loader.loadAsync(spec.glb_path);
      const model = gltf.scene;
      model.traverse((node) => {
        if (node.isMesh) {
          node.castShadow = true;
          node.receiveShadow = true;
        }
      });
      const root = new THREE.Group();
      root.add(model);
      return {
        root,
        bodyRoot: model,
        torsoPivot: model,
        headPivot: model,
        leftArm: { shoulder: new THREE.Group(), elbow: new THREE.Group() },
        rightArm: { shoulder: new THREE.Group(), elbow: new THREE.Group() },
        leftLeg: { hip: new THREE.Group(), knee: new THREE.Group() },
        rightLeg: { hip: new THREE.Group(), knee: new THREE.Group() },
        archetype: 'glb_custom',
        baseHeight: spec.height_m || 1.75,
        isExternalGlb: true,
      };
    } catch (err) {
      console.warn('GLB load failed, falling back to stylized character:', err);
    }
  }

  if (spec.archetype === 'stickman_3d') return buildStickman3D(spec);
  if (spec.archetype === 'voxel_pixel') return buildVoxelCharacter(spec);
  return buildStylizedCharacter(spec);
}

export function animateCharacterRig(rig, action, tGlobal, sceneLocalT, beatIndex = 0) {
  if (!rig) return;
  if (rig.isExternalGlb) {
    rig.bodyRoot.position.y = Math.abs(Math.sin(tGlobal * 3.0)) * 0.04;
    return;
  }

  const stepPhase = rig.archetype === 'voxel_pixel'
    ? Math.floor(tGlobal * 10) / 10
    : tGlobal;

  const baseY = rig.archetype === 'voxel_pixel' ? 0.82 : (rig.archetype === 'stickman_3d' ? 0.88 : 0.90);
  rig.bodyRoot.position.set(0, baseY, 0);
  rig.bodyRoot.rotation.set(0, 0, 0);
  rig.torsoPivot.rotation.set(0, 0, 0);
  rig.headPivot.rotation.set(0, 0, 0);
  rig.leftArm.shoulder.rotation.set(0, 0, 0.14);
  rig.leftArm.elbow.rotation.set(-0.2, 0, 0);
  rig.rightArm.shoulder.rotation.set(0, 0, -0.14);
  rig.rightArm.elbow.rotation.set(-0.2, 0, 0);
  rig.leftLeg.hip.rotation.set(0, 0, 0);
  rig.leftLeg.knee.rotation.set(0, 0, 0);
  rig.rightLeg.hip.rotation.set(0, 0, 0);
  rig.rightLeg.knee.rotation.set(0, 0, 0);

  const breathe = Math.sin(stepPhase * 2.6 + beatIndex);

  switch (action) {
    case 'walk': {
      const s = Math.sin(stepPhase * 6.5);
      const c = Math.cos(stepPhase * 6.5);
      rig.bodyRoot.position.y = baseY + Math.abs(s) * 0.045;
      rig.torsoPivot.rotation.x = 0.08;
      rig.torsoPivot.rotation.y = s * 0.10;
      rig.leftLeg.hip.rotation.x = s * 0.58;
      rig.rightLeg.hip.rotation.x = -s * 0.58;
      rig.leftLeg.knee.rotation.x = Math.max(0, -c * 0.45);
      rig.rightLeg.knee.rotation.x = Math.max(0, c * 0.45);
      rig.leftArm.shoulder.rotation.x = -s * 0.48;
      rig.rightArm.shoulder.rotation.x = s * 0.48;
      rig.headPivot.rotation.y = Math.sin(stepPhase * 1.4) * 0.08;
      break;
    }
    case 'run': {
      const s = Math.sin(stepPhase * 11.0);
      const c = Math.cos(stepPhase * 11.0);
      rig.bodyRoot.position.y = baseY + Math.abs(s) * 0.09;
      rig.torsoPivot.rotation.x = 0.24;
      rig.leftLeg.hip.rotation.x = s * 0.92;
      rig.rightLeg.hip.rotation.x = -s * 0.92;
      rig.leftLeg.knee.rotation.x = Math.max(0.15, -c * 0.78);
      rig.rightLeg.knee.rotation.x = Math.max(0.15, c * 0.78);
      rig.leftArm.shoulder.rotation.x = -s * 0.85;
      rig.rightArm.shoulder.rotation.x = s * 0.85;
      rig.leftArm.elbow.rotation.x = -1.1;
      rig.rightArm.elbow.rotation.x = -1.1;
      break;
    }
    case 'point': {
      rig.bodyRoot.position.y = baseY + breathe * 0.015;
      rig.torsoPivot.rotation.y = -0.18;
      rig.torsoPivot.rotation.x = 0.06;
      rig.rightArm.shoulder.rotation.set(-1.35 + Math.sin(stepPhase * 4.5) * 0.08, 0.1, -0.22);
      rig.rightArm.elbow.rotation.x = -0.15;
      rig.leftArm.shoulder.rotation.set(0.15, 0, 0.24);
      rig.headPivot.rotation.y = -0.12;
      rig.headPivot.rotation.x = -0.05;
      break;
    }
    case 'inspect': {
      rig.bodyRoot.position.y = baseY - 0.04 + breathe * 0.015;
      rig.torsoPivot.rotation.x = 0.26;
      rig.headPivot.rotation.x = 0.22;
      rig.headPivot.rotation.y = Math.sin(stepPhase * 2.4) * 0.24;
      rig.rightArm.shoulder.rotation.set(-1.0, -0.25, -0.15);
      rig.rightArm.elbow.rotation.x = -0.75;
      rig.leftArm.shoulder.rotation.set(-0.4, 0.15, 0.25);
      break;
    }
    case 'react_shock': {
      const bounce = Math.abs(Math.sin(Math.min(sceneLocalT, 1.5) * 3.5)) * 0.09;
      rig.bodyRoot.position.y = baseY + bounce;
      rig.torsoPivot.rotation.x = -0.16;
      rig.headPivot.rotation.x = -0.18;
      rig.leftArm.shoulder.rotation.set(-2.25 + Math.sin(stepPhase * 7) * 0.10, 0, 0.45);
      rig.rightArm.shoulder.rotation.set(-2.25 - Math.sin(stepPhase * 7) * 0.10, 0, -0.45);
      rig.leftArm.elbow.rotation.x = -0.55;
      rig.rightArm.elbow.rotation.x = -0.55;
      break;
    }
    case 'build_operate': {
      const work = Math.sin(stepPhase * 7.2);
      rig.bodyRoot.position.y = baseY + breathe * 0.015;
      rig.torsoPivot.rotation.x = 0.14;
      rig.leftArm.shoulder.rotation.set(-1.05 + work * 0.24, 0.18, 0.12);
      rig.rightArm.shoulder.rotation.set(-1.05 - work * 0.24, -0.18, -0.12);
      rig.leftArm.elbow.rotation.x = -0.82;
      rig.rightArm.elbow.rotation.x = -0.82;
      rig.headPivot.rotation.x = 0.18;
      break;
    }
    case 'sit': {
      rig.bodyRoot.position.y = baseY - 0.34;
      rig.leftLeg.hip.rotation.x = -1.35;
      rig.rightLeg.hip.rotation.x = -1.35;
      rig.leftLeg.knee.rotation.x = 1.32;
      rig.rightLeg.knee.rotation.x = 1.32;
      rig.torsoPivot.rotation.x = 0.06;
      rig.headPivot.rotation.y = Math.sin(stepPhase * 1.8) * 0.18;
      break;
    }
    case 'look_around': {
      rig.bodyRoot.position.y = baseY + breathe * 0.018;
      rig.headPivot.rotation.y = Math.sin(stepPhase * 2.2) * 0.46;
      rig.torsoPivot.rotation.y = Math.sin(stepPhase * 1.1) * 0.16;
      rig.rightArm.shoulder.rotation.set(-0.35, 0, -0.2);
      break;
    }
    case 'idle_breathe':
    default: {
      rig.bodyRoot.position.y = baseY + breathe * 0.02;
      rig.torsoPivot.rotation.x = 0.03 + breathe * 0.015;
      rig.headPivot.rotation.y = Math.sin(stepPhase * 1.3) * 0.14;
      rig.leftArm.shoulder.rotation.z = 0.15 + breathe * 0.03;
      rig.rightArm.shoulder.rotation.z = -0.15 - breathe * 0.03;
      break;
    }
  }
}
