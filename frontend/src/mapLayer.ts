import type { RadarMap } from "./Radar";

export function onLayer(map: RadarMap, layer: string, z?: number) {
  const limits = map.layers?.[layer];
  if (!limits || z === undefined) return true;
  return (
    z * 12 >= Number(limits.AltitudeMin) && z * 12 < Number(limits.AltitudeMax)
  );
}
