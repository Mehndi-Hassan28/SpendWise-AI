"use client";

import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { useReducedMotion } from "framer-motion";
import * as THREE from "three";

function SculpturalCore() {
  const group = useRef<THREE.Group>(null);
  const reduceMotion = useReducedMotion();
  const geometry = useMemo(() => {
    const shape = new THREE.IcosahedronGeometry(1.35, 6);
    const position = shape.getAttribute("position");
    const vertex = new THREE.Vector3();
    for (let index = 0; index < position.count; index += 1) {
      vertex.fromBufferAttribute(position, index).normalize();
      const { x, y, z } = vertex;
      const broadFold = Math.sin(x * 4.2 + z * 1.7) * Math.cos(y * 3.7 - z * 1.25);
      const fineFold = Math.sin(y * 7.4 + x * 2.1) * 0.035;
      const radius = 1 + broadFold * 0.105 + fineFold;
      position.setXYZ(index, x * radius * 1.04, y * radius * 0.92, z * radius);
    }
    shape.computeVertexNormals();
    return shape;
  }, []);

  useFrame(({ clock, pointer }) => {
    if (!group.current) return;
    if (reduceMotion) {
      group.current.rotation.set(0, 0, 0);
      group.current.position.y = 0;
      return;
    }
    const time = clock.getElapsedTime();
    group.current.rotation.y = time * 0.12 + pointer.x * 0.08;
    group.current.rotation.x = Math.sin(time * 0.22) * 0.07 + pointer.y * 0.045;
    group.current.position.y = Math.sin(time * 0.52) * 0.055;
  });

  return <group ref={group}>
    <mesh geometry={geometry} castShadow receiveShadow>
      <meshPhysicalMaterial color="#173D32" roughness={0.31} metalness={0.13} clearcoat={0.88} clearcoatRoughness={0.24} />
    </mesh>
    <mesh rotation={[0.58, 0.26, -0.42]}>
      <torusGeometry args={[1.62, 0.014, 8, 180, Math.PI * 1.72]} />
      <meshStandardMaterial color="#C7E88B" emissive="#8bab59" emissiveIntensity={0.18} roughness={0.42} />
    </mesh>
    <mesh rotation={[-0.8, 0.12, 0.66]}>
      <torusGeometry args={[1.77, 0.008, 8, 180, Math.PI * 1.48]} />
      <meshStandardMaterial color="#DCE7D9" transparent opacity={0.62} roughness={0.5} />
    </mesh>
  </group>;
}

function Scene() {
  return <Canvas camera={{ position: [0, 0, 4.7], fov: 36 }} dpr={[1, 1.5]} gl={{ alpha: true, antialias: true }}>
    <ambientLight intensity={1.15} />
    <directionalLight position={[3.5, 4, 4]} intensity={3.2} color="#fff8e8" />
    <pointLight position={[-3.2, -1.5, 2]} intensity={18} distance={8} color="#C7E88B" />
    <pointLight position={[2.5, -2.4, -2]} intensity={9} distance={7} color="#83a88d" />
    <SculpturalCore />
  </Canvas>;
}

export default Scene;
