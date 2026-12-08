/**
 * The files of a drag-and-drop, with dropped FOLDERS opened up.
 *
 * On a Mac, Safari opens a downloaded ZIP by itself, so what looks like "the
 * ZIP" in Downloads is often a folder of photos. Dropping a folder gives the
 * page a single nameless entry (no photos) unless the folder is walked like
 * this. Works in Edge/WebView2 and Safari/WKWebView.
 */

// OS clutter inside folders, never photos the user meant to add
const JUNK = new Set([".ds_store", "thumbs.db", "desktop.ini"]);
const isJunk = (name: string) => JUNK.has(name.toLowerCase()) || name.startsWith("._") || name.startsWith(".");

const fileOf = (entry: FileSystemFileEntry) =>
  new Promise<File>((resolve, reject) => entry.file(resolve, reject));

async function readAll(dir: FileSystemDirectoryEntry): Promise<FileSystemEntry[]> {
  const reader = dir.createReader();
  const all: FileSystemEntry[] = [];
  // readEntries returns at most ~100 entries per call: keep reading until empty
  for (;;) {
    const part = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!part.length) return all;
    all.push(...part);
  }
}

async function walk(entry: FileSystemEntry, out: File[]): Promise<void> {
  if (entry.isFile) {
    if (!isJunk(entry.name)) out.push(await fileOf(entry as FileSystemFileEntry));
  } else if (entry.isDirectory) {
    for (const child of await readAll(entry as FileSystemDirectoryEntry)) await walk(child, out);
  }
}

/** Files dropped on the page; folders (and folders inside them) are replaced by the files they hold. */
export async function filesFromDrop(dt: DataTransfer): Promise<File[]> {
  // The entries must be taken before the first await: the drop data is emptied after the event
  const entries = Array.from(dt.items ?? [])
    .filter((i) => i.kind === "file")
    .map((i) => i.webkitGetAsEntry?.() ?? null);
  const plain = Array.from(dt.files);
  if (!entries.some((e) => e?.isDirectory)) return plain;
  const out: File[] = [];
  for (const e of entries) if (e) await walk(e, out);
  return out;
}
