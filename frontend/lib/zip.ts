/**
 * Minimal ZIP reader for the browser, so photos inside a ZIP can be shrunk
 * before they are uploaded from another computer.
 *
 * Reads only the parts it needs with File.slice(), so a 1.5 GB ZIP is never
 * loaded into memory. Supports ZIP64 (big archives) and the two ways ZIP tools
 * store files (stored / deflate). Deflate uses the browser's built-in
 * DecompressionStream, so no extra library is needed.
 *
 * Anything it cannot read (encrypted, other compression, damaged) makes
 * readZipEntries() return null, and the caller sends the ZIP as it is.
 */

export interface ZipEntry {
  path: string;            // full path inside the ZIP ("folder/IMG_1.jpg")
  name: string;            // file name only ("IMG_1.jpg")
  isDir: boolean;
  method: number;          // 0 = stored, 8 = deflate
  compressedSize: number;
  size: number;            // uncompressed size
  localHeaderOffset: number;
}

const SIG_EOCD = 0x06054b50;
const SIG_ZIP64_LOCATOR = 0x07064b50;
const SIG_ZIP64_EOCD = 0x06064b50;
const SIG_CENTRAL = 0x02014b50;
const SIG_LOCAL = 0x04034b50;
const U16_MAX = 0xffff;
const U32_MAX = 0xffffffff;

async function readBytes(file: Blob, start: number, end: number): Promise<DataView> {
  return new DataView(await file.slice(start, end).arrayBuffer());
}

const u64 = (v: DataView, at: number) => Number(v.getBigUint64(at, true));

/** True when this browser can unpack deflate-compressed ZIP entries. */
export function canUnzip(): boolean {
  if (typeof DecompressionStream === "undefined") return false;
  try {
    new DecompressionStream("deflate-raw" as CompressionFormat);
    return true;
  } catch {
    return false;
  }
}

/** List the entries of a ZIP, or null when it can't be read here. */
export async function readZipEntries(file: Blob): Promise<ZipEntry[] | null> {
  try {
    if (!canUnzip() || file.size < 22) return null;

    // End-of-central-directory record: in the last 22 bytes + up to 64 KB comment
    const tailStart = Math.max(0, file.size - (22 + 0xffff));
    const tail = await readBytes(file, tailStart, file.size);
    let eocd = -1;
    for (let i = tail.byteLength - 22; i >= 0; i--) {
      if (tail.getUint32(i, true) === SIG_EOCD) { eocd = i; break; }
    }
    if (eocd < 0) return null;

    let count = tail.getUint16(eocd + 10, true);
    let cdSize = tail.getUint32(eocd + 12, true);
    let cdOffset = tail.getUint32(eocd + 16, true);

    // ZIP64: the real numbers live in a separate record
    if (count === U16_MAX || cdSize === U32_MAX || cdOffset === U32_MAX) {
      const loc = eocd - 20;
      if (loc < 0 || tail.getUint32(loc, true) !== SIG_ZIP64_LOCATOR) return null;
      const z64At = u64(tail, loc + 8);
      const z64 = await readBytes(file, z64At, z64At + 56);
      if (z64.getUint32(0, true) !== SIG_ZIP64_EOCD) return null;
      count = u64(z64, 32);
      cdSize = u64(z64, 40);
      cdOffset = u64(z64, 48);
    }
    if (cdOffset + cdSize > file.size) return null;

    const cd = await readBytes(file, cdOffset, cdOffset + cdSize);
    const utf8 = new TextDecoder("utf-8");
    const entries: ZipEntry[] = [];
    let p = 0;
    for (let n = 0; n < count; n++) {
      if (p + 46 > cd.byteLength || cd.getUint32(p, true) !== SIG_CENTRAL) return null;
      const flags = cd.getUint16(p + 8, true);
      const method = cd.getUint16(p + 10, true);
      let compressedSize = cd.getUint32(p + 20, true);
      let size = cd.getUint32(p + 24, true);
      const nameLen = cd.getUint16(p + 28, true);
      const extraLen = cd.getUint16(p + 30, true);
      const commentLen = cd.getUint16(p + 32, true);
      let localHeaderOffset = cd.getUint32(p + 42, true);
      const path = utf8.decode(new Uint8Array(cd.buffer, cd.byteOffset + p + 46, nameLen));

      // ZIP64 extra field: 64-bit values for whichever fields are 0xFFFFFFFF
      let e = p + 46 + nameLen;
      const extraEnd = e + extraLen;
      while (e + 4 <= extraEnd) {
        const id = cd.getUint16(e, true);
        const len = cd.getUint16(e + 2, true);
        if (id === 0x0001) {
          let q = e + 4;
          if (size === U32_MAX) { size = u64(cd, q); q += 8; }
          if (compressedSize === U32_MAX) { compressedSize = u64(cd, q); q += 8; }
          if (localHeaderOffset === U32_MAX) { localHeaderOffset = u64(cd, q); }
        }
        e += 4 + len;
      }

      const isDir = path.endsWith("/") || path.endsWith("\\");
      if (!isDir) {
        if (flags & 0x1) return null;                 // encrypted
        if (method !== 0 && method !== 8) return null; // unusual compression
      }
      const clean = path.replace(/\\/g, "/");
      entries.push({
        path,
        name: clean.slice(clean.lastIndexOf("/") + 1),
        isDir,
        method,
        compressedSize,
        size,
        localHeaderOffset,
      });
      p = extraEnd + commentLen;
    }
    return entries;
  } catch {
    return null;
  }
}

/** The uncompressed contents of one ZIP entry. */
export async function readZipEntry(file: Blob, entry: ZipEntry): Promise<Blob> {
  const local = await readBytes(file, entry.localHeaderOffset, entry.localHeaderOffset + 30);
  if (local.getUint32(0, true) !== SIG_LOCAL) throw new Error(`Damaged ZIP entry: ${entry.path}`);
  const start = entry.localHeaderOffset + 30 + local.getUint16(26, true) + local.getUint16(28, true);
  const raw = file.slice(start, start + entry.compressedSize);
  if (entry.method === 0) return raw;
  const stream = raw.stream().pipeThrough(new DecompressionStream("deflate-raw" as CompressionFormat));
  return new Response(stream).blob();
}
