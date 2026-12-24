import { RANGES, type HistoryPoint, type Range } from '../model/network';

interface Bucket { at: number; sum: number; min: number; max: number; sent: number; lost: number }

const RANGE_KEYS = Object.keys(RANGES) as Range[];

/** Le misure di un dispositivo, riassunte in intervalli: più indietro si guarda, più sono larghi. */
export class History {
  private readonly buckets: Record<Range, Bucket[]> = { '10m': [], '1h': [], '24h': [] };

  add(at: number, rtt: number | null) {
    for (const range of RANGE_KEYS) {
      const { spanMs, bucketMs } = RANGES[range];
      const list = this.buckets[range];
      const start = Math.floor(at / bucketMs) * bucketMs;
      let bucket = list.at(-1);
      if (bucket?.at !== start) {
        bucket = { at: start, sum: 0, min: Infinity, max: -Infinity, sent: 0, lost: 0 };
        list.push(bucket);
        while (list[0]!.at < start - spanMs) list.shift();
      }
      bucket.sent++;
      if (rtt === null) {
        bucket.lost++;
      } else {
        bucket.sum += rtt;
        bucket.min = Math.min(bucket.min, rtt);
        bucket.max = Math.max(bucket.max, rtt);
      }
    }
  }

  read(range: Range): HistoryPoint[] {
    return this.buckets[range].map(({ at, sum, min, max, sent, lost }) => {
      const answered = sent - lost;
      return answered
        ? { at, avg: sum / answered, min, max, sent, lost }
        : { at, avg: null, min: null, max: null, sent, lost };
    });
  }
}
