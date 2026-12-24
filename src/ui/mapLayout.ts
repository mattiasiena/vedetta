import { CARRIERS, type Device } from '../model/network';

export interface Station { id: string; x: number; y: number }

/** Un pezzo di linea. Il suo aspetto dipende dai due dispositivi: da chi parte e a chi arriva. */
export interface Segment { headId: string; toId: string; d: string }

export interface MapLayout {
  stations: Station[];
  segments: Segment[];
  width: number;
  height: number;
  /** Quanto è largo lo spazio sopra e sotto il primo tratto, prima che le linee si dividano. */
  room: number;
}

type Node = Pick<Device, 'id' | 'kind' | 'via'>;

interface Tree {
  /** Da Internet al primo apparato, compresi. */
  chain: Node[];
  /** Ogni apparato con i dispositivi collegati direttamente, il primo apparato per primo. */
  lines: { head: Node; parent: Node | null; leaves: Node[] }[];
}

function readTree(devices: Node[]): Tree {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const parentOf = (d: Node) => (d.via ? byId.get(d.via) : undefined);
  const root = devices.find((d) => !parentOf(d) && CARRIERS.has(d.kind)) ?? devices.find((d) => !parentOf(d));
  if (!root) return { chain: [], lines: [] };

  const chain: Node[] = [];
  for (let d = devices.find((n) => n.kind === 'internet'); d; d = parentOf(d)) chain.push(d);
  if (chain.at(-1) !== root) chain.splice(0, chain.length, root);

  const placed = new Set(chain);
  // Chi non si sa dove sia collegato finisce sulla linea del primo apparato.
  const childrenOf = (head: Node) =>
    devices.filter((d) => !placed.has(d) && (parentOf(d) === head || (head === root && !parentOf(d))));
  const isHead = (d: Node) => CARRIERS.has(d.kind) || devices.some((c) => c.via === d.id);

  const lines: Tree['lines'] = [];
  const visit = (head: Node, parent: Node | null) => {
    const children = childrenOf(head);
    lines.push({ head, parent, leaves: children.filter((d) => !isHead(d)) });
    for (const next of children.filter(isHead)) visit(next, head);
  };
  for (const head of chain.toReversed()) if (head.kind !== 'internet') visit(head, null);
  return { chain, lines: lines.filter((l) => l.parent || l.leaves.length > 0) };
}

/* ---------- Schermi larghi: le linee vanno da sinistra a destra ---------- */

/** I nomi sono larghi al massimo quanto una colonna. */
const MIN_COLUMN = 90;
/** Dove le linee si dividono la salita passa tra due nomi: servono anche il suo spessore e un po' d'aria. */
const MIN_FORK = MIN_COLUMN + 16;
const ROW_GAP = 156;
const ROW_TOP = 46;
const ROW_BOTTOM = 92;
/** Spazio libero sopra e sotto il primo tratto, dove stanno il titolo e i numeri. */
const ROOM_ABOVE = 226;
const ROOM_BELOW = 226;
const ROOM_COLUMNS = 3;
const BEND = 18;

export function wideLayout(devices: Node[], width: number): MapLayout {
  const { chain, lines } = readTree(devices);
  const trunk = Math.max(ROOM_COLUMNS, chain.length);
  const columnOf = new Map<Node, number>(chain.map((d, i) => [d, i + trunk - chain.length]));

  const available = Math.max(trunk + 2, Math.floor((width - MIN_FORK) / MIN_COLUMN) + 1);
  const rows: { head: Node; parent: Node | null; first: number; leaves: Node[] }[] = [];
  for (const { head, parent, leaves } of lines) {
    if (parent) columnOf.set(head, Math.max(trunk, columnOf.get(parent)! + 1));
    const first = parent ? columnOf.get(head)! + 1 : trunk;
    const capacity = Math.max(1, available - first);
    for (let i = 0; i === 0 || i < leaves.length; i += capacity) {
      rows.push({ head, parent: i === 0 ? parent : null, first, leaves: leaves.slice(i, i + capacity) });
    }
  }

  const columns = Math.max(trunk, ...rows.map((r) => r.first + r.leaves.length));
  const step = Math.min(width / columns, (width - MIN_FORK) / (columns - 1));
  const fork = Math.max(step, MIN_FORK);
  const x = (column: number) => (column + 0.5) * step + (column < trunk ? 0 : fork - step);
  const halfway = (from: Node) => x(columnOf.get(from)!) + (columnOf.get(from)! === trunk - 1 ? fork : step) / 2;

  const middle = ((rows.length - 1) * ROW_GAP) / 2;
  const top = Math.max(ROW_TOP, ROOM_ABOVE - middle);
  const trunkY = top + Math.max(0, middle);
  const rowY = (row: number) => top + row * ROW_GAP;

  const at = new Map<Node, { x: number; y: number }>(chain.map((d) => [d, { x: x(columnOf.get(d)!), y: trunkY }]));
  const segments: Segment[] = [];
  for (let i = 1; i < chain.length; i++) {
    const [from, to] = [chain[i]!, chain[i - 1]!];
    segments.push({ headId: from.id, toId: to.id, d: `M${at.get(from)!.x} ${trunkY}H${at.get(to)!.x}` });
  }

  rows.forEach(({ head, parent, first, leaves }, i) => {
    const y = rowY(i);
    if (parent) {
      at.set(head, { x: x(columnOf.get(head)!), y });
      segments.push({ headId: parent.id, toId: head.id, d: bend(at.get(parent)!, at.get(head)!, halfway(parent)) });
    }
    leaves.forEach((leaf, j) => {
      const from = j === 0 ? at.get(head)! : at.get(leaves[j - 1]!)!;
      at.set(leaf, { x: x(first + j), y });
      segments.push({ headId: head.id, toId: leaf.id, d: bend(from, at.get(leaf)!, halfway(head)) });
    });
  });

  return {
    stations: [...at].map(([d, p]) => ({ id: d.id, ...p })),
    segments,
    width,
    height: Math.max(rowY(rows.length - 1) + ROW_BOTTOM, trunkY + ROOM_BELOW),
    room: x(trunk - 1) + fork / 2,
  };
}

/** Collega due punti come su una mappa della metropolitana: tratti dritti e angoli smussati a 45 gradi. */
function bend(from: { x: number; y: number }, to: { x: number; y: number }, turn: number): string {
  if (from.y === to.y) return `M${from.x} ${from.y}H${to.x}`;
  const cut = Math.min(BEND, Math.abs(to.y - from.y) / 2);
  const down = Math.sign(to.y - from.y) * cut;
  return `M${from.x} ${from.y}H${turn - cut}L${turn} ${from.y + down}V${to.y - down}L${turn + cut} ${to.y}H${to.x}`;
}

/* ---------- Schermi stretti: le linee scendono, una fermata per riga ---------- */

const TRUNK_X = 22;
const BRANCH_X = 58;
const STOP_HEIGHT = 52;

export function narrowLayout(devices: Node[], width: number): MapLayout {
  const { chain, lines } = readTree(devices);
  const at = new Map<Node, { x: number; y: number }>();
  const segments: Segment[] = [];
  let y = STOP_HEIGHT / 2;
  const stop = (d: Node, x: number) => { at.set(d, { x, y }); y += STOP_HEIGHT; };

  chain.forEach((d, i) => {
    stop(d, TRUNK_X);
    if (i > 0) segments.push({ headId: d.id, toId: chain[i - 1]!.id, d: `M${TRUNK_X} ${at.get(d)!.y}V${at.get(chain[i - 1]!)!.y}` });
  });
  for (const { head, parent, leaves } of lines) {
    if (parent) {
      stop(head, TRUNK_X);
      segments.push({ headId: parent.id, toId: head.id, d: `M${TRUNK_X} ${at.get(parent)!.y}V${at.get(head)!.y}` });
    }
    leaves.forEach((leaf, i) => {
      stop(leaf, BRANCH_X);
      const from = at.get(i === 0 ? head : leaves[i - 1]!)!;
      const slant = i === 0 ? `L${BRANCH_X} ${from.y + BRANCH_X - TRUNK_X}` : '';
      segments.push({ headId: head.id, toId: leaf.id, d: `M${from.x} ${from.y}${slant}V${at.get(leaf)!.y}` });
    });
  }
  return { stations: [...at].map(([d, p]) => ({ id: d.id, ...p })), segments, width, height: y - STOP_HEIGHT / 2, room: width };
}
