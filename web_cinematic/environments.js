import * as THREE from 'three';
import {
  createGridTexture,
  createSkyDome,
  createWindowGridTexture,
  createWoodPlankTexture,
} from './materials.js';

function buildGearMesh(radius, color, metalness = 0.68, roughness = 0.32) {
  const grp = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(color),
    metalness,
    roughness,
  });
  const ring = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 0.26, 20), mat);
  ring.rotation.x = Math.PI / 2;
  ring.castShadow = true;
  ring.receiveShadow = true;
  grp.add(ring);

  const hub = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.34, radius * 0.34, 0.34, 14), mat);
  hub.rotation.x = Math.PI / 2;
  grp.add(hub);

  const teeth = 10;
  for (let i = 0; i < teeth; i += 1) {
    const a = (i / teeth) * Math.PI * 2;
    const tooth = new THREE.Mesh(new THREE.BoxGeometry(radius * 0.24, radius * 0.28, 0.25), mat);
    tooth.position.set(Math.cos(a) * (radius * 1.06), Math.sin(a) * (radius * 1.06), 0);
    tooth.rotation.z = a;
    tooth.castShadow = true;
    grp.add(tooth);
  }
  return grp;
}

function buildPropMesh(prop) {
  const color = prop.color || '#38bdf8';
  const mat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(color),
    metalness: prop.metalness ?? 0.35,
    roughness: prop.roughness ?? 0.45,
    emissive: prop.geometry === 'beacon' ? new THREE.Color(color) : new THREE.Color('#000000'),
    emissiveIntensity: prop.geometry === 'beacon' ? 0.9 : 0.0,
  });

  let mesh;
  switch (prop.geometry) {
    case 'gear':
      mesh = buildGearMesh(0.72, color, prop.metalness ?? 0.72, prop.roughness ?? 0.30);
      break;
    case 'cylinder':
      mesh = new THREE.Mesh(new THREE.CylinderGeometry(0.45, 0.48, 1.0, 20), mat);
      break;
    case 'sphere':
      mesh = new THREE.Mesh(new THREE.SphereGeometry(0.55, 22, 18), mat);
      break;
    case 'beacon':
      mesh = new THREE.Mesh(new THREE.OctahedronGeometry(0.42, 0), mat);
      break;
    case 'ship_hull':
      mesh = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.65, 1.1), mat);
      break;
    case 'console': {
      mesh = new THREE.Group();
      const base = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.85, 0.55), mat);
      base.castShadow = true;
      const screenMat = new THREE.MeshStandardMaterial({
        color: '#0ea5e9',
        emissive: '#38bdf8',
        emissiveIntensity: 1.1,
        roughness: 0.15,
      });
      const screen = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.48, 0.06), screenMat);
      screen.position.set(0, 0.62, -0.08);
      screen.rotation.x = -0.3;
      mesh.add(base, screen);
      break;
    }
    case 'arch':
      mesh = new THREE.Mesh(new THREE.TorusGeometry(1.4, 0.18, 12, 24, Math.PI), mat);
      break;
    case 'box':
    default:
      mesh = new THREE.Mesh(new THREE.BoxGeometry(1.0, 1.0, 1.0), mat);
      break;
  }

  mesh.traverse((node) => {
    if (node.isMesh) {
      node.castShadow = true;
      node.receiveShadow = true;
    }
  });

  const pos = prop.position || [0, 0.5, 0];
  const scl = prop.scale || [1, 1, 1];
  mesh.position.set(pos[0] || 0, pos[1] || 0.5, pos[2] || 0);
  mesh.scale.set(scl[0] || 1, scl[1] || 1, scl[2] || 1);

  return {
    mesh,
    basePos: mesh.position.clone(),
    spinSpeed: prop.spin_speed || 0,
  };
}

export function buildEnvironmentSet(envSpec) {
  const group = new THREE.Group();
  const animatedRefs = {
    waterMesh: null,
    waterBaseY: null,
    particles: null,
    props: [],
    extraSpinners: [],
  };

  // Sky gradient dome
  group.add(createSkyDome(envSpec.sky_top || '#070b16', envSpec.sky_horizon || '#1a2b45'));

  const setting = envSpec.setting_type || 'dramatic_stage';

  // Ground plane tailored to setting
  if (setting === 'ocean_storm') {
    const deckMat = new THREE.MeshStandardMaterial({
      map: createWoodPlankTexture('#5c3921', '#261409'),
      roughness: 0.72,
      metalness: 0.08,
    });
    const deck = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.45, 7.2), deckMat);
    deck.position.y = -0.225;
    deck.receiveShadow = true;
    group.add(deck);

    // Ship railing posts
    const railMat = new THREE.MeshStandardMaterial({ color: '#3b2414', roughness: 0.78 });
    [-3.3, 3.3].forEach((rx) => {
      for (let rz = -3.0; rz <= 3.0; rz += 1.5) {
        const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, 0.95, 10), railMat);
        post.position.set(rx, 0.48, rz);
        post.castShadow = true;
        group.add(post);
      }
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.08, 6.4), railMat);
      bar.position.set(rx, 0.92, 0);
      bar.castShadow = true;
      group.add(bar);
    });

    // Surrounding animated 3D ocean surface
    const seaGeo = new THREE.PlaneGeometry(58, 58, 36, 36);
    seaGeo.rotateX(-Math.PI / 2);
    const seaMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color('#0c3b5e'),
      roughness: 0.24,
      metalness: 0.42,
      flatShading: true,
    });
    const sea = new THREE.Mesh(seaGeo, seaMat);
    sea.position.y = -0.65;
    sea.receiveShadow = true;
    group.add(sea);

    const posAttr = seaGeo.attributes.position;
    const baseY = new Float32Array(posAttr.count);
    for (let i = 0; i < posAttr.count; i += 1) baseY[i] = posAttr.getY(i);
    animatedRefs.waterMesh = sea;
    animatedRefs.waterBaseY = baseY;
  } else if (setting === 'medical_lab') {
    const floorMat = new THREE.MeshStandardMaterial({
      map: createGridTexture('#0b1726', '#22d3ee', 14),
      roughness: 0.28,
      metalness: 0.22,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(42, 42), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const holoRing = new THREE.Mesh(
      new THREE.TorusGeometry(2.2, 0.05, 12, 48),
      new THREE.MeshStandardMaterial({
        color: '#22d3ee',
        emissive: '#06b6d4',
        emissiveIntensity: 1.2,
      })
    );
    holoRing.rotation.x = Math.PI / 2;
    holoRing.position.y = 0.06;
    group.add(holoRing);
    animatedRefs.extraSpinners.push({ mesh: holoRing, speed: 0.45, axis: 'z' });
  } else if (setting === 'factory_machine') {
    const floorMat = new THREE.MeshStandardMaterial({
      map: createGridTexture('#18181b', '#f59e0b', 12),
      roughness: 0.45,
      metalness: 0.55,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(42, 42), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const bigGear = buildGearMesh(2.2, '#475569', 0.82, 0.30);
    bigGear.position.set(-2.6, 2.3, -3.5);
    group.add(bigGear);
    animatedRefs.extraSpinners.push({ mesh: bigGear, speed: 0.55, axis: 'z' });

    const sideGear = buildGearMesh(1.4, '#d97706', 0.72, 0.34);
    sideGear.position.set(2.8, 1.8, -3.8);
    group.add(sideGear);
    animatedRefs.extraSpinners.push({ mesh: sideGear, speed: -0.85, axis: 'z' });
  } else if (setting === 'neon_city') {
    const roadMat = new THREE.MeshStandardMaterial({
      map: createGridTexture('#090d16', '#38bdf8', 16),
      roughness: 0.18,
      metalness: 0.45,
    });
    const road = new THREE.Mesh(new THREE.PlaneGeometry(48, 48), roadMat);
    road.rotation.x = -Math.PI / 2;
    road.receiveShadow = true;
    group.add(road);

    const winTex = createWindowGridTexture('#0f172a', '#38bdf8');
    const winTexAmber = createWindowGridTexture('#111827', '#f43f5e');
    const towerPositions = [
      [-4.2, -5.0, 2.2, 8.5, 2.2, winTex],
      [4.2, -4.8, 2.0, 9.5, 2.0, winTexAmber],
      [-5.5, -1.2, 1.8, 6.2, 2.4, winTexAmber],
      [5.4, -1.5, 1.9, 7.2, 2.2, winTex],
      [0.0, -7.8, 3.2, 11.0, 2.6, winTex],
    ];
    towerPositions.forEach(([tx, tz, sx, sy, sz, tex]) => {
      const b = new THREE.Mesh(
        new THREE.BoxGeometry(sx, sy, sz),
        new THREE.MeshStandardMaterial({ map: tex, roughness: 0.35, metalness: 0.35 })
      );
      b.position.set(tx, sy / 2, tz);
      b.castShadow = true;
      b.receiveShadow = true;
      group.add(b);
    });
  } else {
    // dramatic_stage / medieval_courtyard / orbital_space
    const floorMat = new THREE.MeshStandardMaterial({
      map: createGridTexture(envSpec.ground_color || '#111827', '#38bdf8', 12),
      roughness: 0.36,
      metalness: 0.25,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(46, 46), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const stageDisc = new THREE.Mesh(
      new THREE.CylinderGeometry(3.2, 3.4, 0.14, 36),
      new THREE.MeshStandardMaterial({
        color: '#0f172a',
        roughness: 0.30,
        metalness: 0.45,
      })
    );
    stageDisc.position.y = 0.02;
    stageDisc.receiveShadow = true;
    group.add(stageDisc);
  }

  // Instantiate scenario props from EnvironmentSpec
  (envSpec.props || []).forEach((prop) => {
    const built = buildPropMesh(prop);
    group.add(built.mesh);
    animatedRefs.props.push(built);
  });

  // Atmospheric dust / embers / stars particle field
  const pCount = 160;
  const pGeo = new THREE.BufferGeometry();
  const positions = new Float32Array(pCount * 3);
  for (let i = 0; i < pCount; i += 1) {
    positions[i * 3 + 0] = (Math.sin(i * 19.3) * 0.5 + 0.5 - 0.5) * 14.0;
    positions[i * 3 + 1] = ((i * 7.13) % 6.0) + 0.35;
    positions[i * 3 + 2] = (Math.cos(i * 11.7) * 0.5 + 0.5 - 0.5) * 14.0 - 2.0;
  }
  pGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const pMat = new THREE.PointsMaterial({
    color: setting === 'factory_machine' ? '#fbbf24' : '#7dd3fc',
    size: 0.065,
    transparent: true,
    opacity: 0.68,
  });
  const particles = new THREE.Points(pGeo, pMat);
  group.add(particles);
  animatedRefs.particles = particles;

  return { group, animatedRefs };
}

export function animateEnvironmentSet(envRuntime, tGlobal) {
  if (!envRuntime || !envRuntime.animatedRefs) return;
  const refs = envRuntime.animatedRefs;

  if (refs.waterMesh && refs.waterBaseY) {
    const pos = refs.waterMesh.geometry.attributes.position;
    for (let i = 0; i < pos.count; i += 1) {
      const vx = pos.getX(i);
      const vz = pos.getZ(i);
      const wave = Math.sin(vx * 0.45 + tGlobal * 2.2) * 0.24 + Math.cos(vz * 0.38 + tGlobal * 1.7) * 0.18;
      pos.setY(i, refs.waterBaseY[i] + wave);
    }
    pos.needsUpdate = true;
    refs.waterMesh.geometry.computeVertexNormals();
  }

  refs.props.forEach((p, idx) => {
    if (p.spinSpeed) {
      p.mesh.rotation.y = tGlobal * p.spinSpeed;
    }
    p.mesh.position.y = p.basePos.y + Math.sin(tGlobal * 1.8 + idx) * 0.04;
  });

  refs.extraSpinners.forEach((s) => {
    s.mesh.rotation[s.axis || 'z'] = tGlobal * (s.speed || 0.5);
  });

  if (refs.particles) {
    refs.particles.rotation.y = tGlobal * 0.04;
    refs.particles.position.y = Math.sin(tGlobal * 0.6) * 0.15;
  }
}
