"use client";

import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Color, Vector3, type Group, type Mesh, type MeshPhysicalMaterial } from "three";
import { useReducedMotion } from "framer-motion";
import type { AgentId } from "@/components/agents/types";

const agentGlow: Record<AgentId, string> = {
  "trend-scout": "#C8F169",
  "influencer-intel": "#DCEBC2",
  "campaign-auditor": "#9DBD81",
};

function Orb({ agentId, reduceMotion }: { agentId: AgentId; reduceMotion: boolean }) {
  const group = useRef<Group>(null);
  const core = useRef<Mesh>(null);
  const glow = useRef<MeshPhysicalMaterial>(null);
  const targetGlow = useMemo(() => new Color(agentGlow[agentId]), [agentId]);
  const targetScale = useMemo(() => {
    const scale = agentId === "influencer-intel" ? 1.04 : agentId === "campaign-auditor" ? 0.97 : 1;
    return new Vector3(scale, scale, scale);
  }, [agentId]);

  useFrame(({ clock }, delta) => {
    if (reduceMotion) return;
    if (group.current) {
      group.current.rotation.y += delta * 0.12;
      group.current.rotation.x = Math.sin(clock.elapsedTime * 0.3) * 0.06;
      group.current.position.y = Math.sin(clock.elapsedTime * 0.65) * 0.035;
    }
    if (core.current) {
      core.current.scale.lerp(targetScale, Math.min(delta * 4, 1));
    }
    if (glow.current) glow.current.emissive.lerp(targetGlow, Math.min(delta * 2.4, 1));
  });

  return (
    <group ref={group}>
      <mesh ref={core}>
        <icosahedronGeometry args={[0.68, 4]} />
        <meshPhysicalMaterial color="#103C32" roughness={0.24} metalness={0.18} clearcoat={0.8} clearcoatRoughness={0.2} emissive="#C8F169" emissiveIntensity={0.13} ref={glow} />
      </mesh>
      <mesh rotation={[0.34, 0.2, -0.2]} scale={1.09}>
        <icosahedronGeometry args={[0.68, 1]} />
        <meshBasicMaterial color={agentGlow[agentId]} wireframe transparent opacity={0.23} />
      </mesh>
      {Array.from({ length: 12 }, (_, index) => {
        const angle = (index / 12) * Math.PI * 2;
        const radius = index % 2 === 0 ? 1.08 : 0.95;
        return <mesh key={index} position={[Math.cos(angle) * radius, Math.sin(angle * 1.4) * 0.72, Math.sin(angle) * radius]}><sphereGeometry args={[0.018 + (index % 3) * 0.004, 8, 8]} /><meshBasicMaterial color={agentGlow[agentId]} transparent opacity={0.7} /></mesh>;
      })}
    </group>
  );
}

export function AIOrbScene({ agentId }: { agentId: AgentId }) {
  const reduceMotion = useReducedMotion();

  return (
    <Canvas className="ai-orb-canvas" aria-hidden="true" dpr={[1, 1.35]} frameloop={reduceMotion ? "demand" : "always"} camera={{ position: [0, 0, 3.1], fov: 38 }} gl={{ alpha: true, antialias: false, powerPreference: "low-power" }}>
      <ambientLight intensity={1.35} />
      <pointLight position={[2, 2, 2]} color="#F1F8D9" intensity={18} distance={5} />
      <pointLight position={[-2, -1, 1]} color={agentGlow[agentId]} intensity={8} distance={4} />
      <Orb agentId={agentId} reduceMotion={Boolean(reduceMotion)} />
    </Canvas>
  );
}
