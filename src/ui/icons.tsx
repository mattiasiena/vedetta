import {
  Bot, Camera, CircleHelp, Globe, HardDrive, Laptop, Monitor, Network, Printer, Router, Server, Smartphone, Speaker, Thermometer, Tv, Wifi,
  type LucideIcon,
} from 'lucide-react';
import type { DeviceKind } from '../model/network';
import type { Tone } from './format';

const KINDS: Record<DeviceKind, LucideIcon> = {
  internet: Globe, router: Router, switch: Network, ap: Wifi,
  nas: HardDrive, server: Server, desktop: Monitor, laptop: Laptop, phone: Smartphone, tv: Tv,
  printer: Printer, camera: Camera, thermostat: Thermometer, speaker: Speaker, vacuum: Bot, unknown: CircleHelp,
};

export function KindIcon({ kind }: { kind: DeviceKind }) {
  const Icon = KINDS[kind];
  return <Icon size={20} strokeWidth={1.9} aria-hidden />;
}

/** Ogni stato ha una forma sua, oltre al colore: cerchio pieno, triangolo, croce, cerchio vuoto. */
export function ToneIcon({ tone }: { tone: Tone }) {
  return (
    <svg className={`tone tone-${tone}`} viewBox="0 0 16 16" width="16" height="16" aria-hidden>
      {tone === 'ok' && <circle cx="8" cy="8" r="5" fill="currentColor" />}
      {tone === 'warning' && <path d="M8 1.5 15 14H1Z" fill="currentColor" stroke="currentColor" strokeLinejoin="round" />}
      {tone === 'critical' && <path d="m3 3 10 10M13 3 3 13" stroke="currentColor" strokeWidth="3.2" strokeLinecap="round" />}
      {tone === 'idle' && <circle cx="8" cy="8" r="4.4" fill="none" stroke="currentColor" strokeWidth="2" />}
    </svg>
  );
}
