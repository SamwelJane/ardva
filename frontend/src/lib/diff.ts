// What changed between two versions of a text, line by line (longest common subsequence).
export type DiffLine = { kind: "same" | "added" | "removed"; text: string };

export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split(/\r?\n/), b = after.split(/\r?\n/);
  let start = 0, enda = a.length, endb = b.length;
  while (start < enda && start < endb && a[start] === b[start]) start++;
  while (enda > start && endb > start && a[enda - 1] === b[endb - 1]) { enda--; endb--; }
  const n = enda - start, m = endb - start;
  const out: DiffLine[] = a.slice(0, start).map((text) => ({ kind: "same", text }));
  if (n * m > 4_000_000) {  // too long to compare finely: the whole middle part is shown as replaced
    out.push(...a.slice(start, enda).map((text): DiffLine => ({ kind: "removed", text })), ...b.slice(start, endb).map((text): DiffLine => ({ kind: "added", text })));
  } else {
    const t = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
      t[i][j] = a[start + i] === b[start + j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
    let i = 0, j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && a[start + i] === b[start + j]) { out.push({ kind: "same", text: a[start + i] }); i++; j++; }
      else if (i < n && (j === m || t[i + 1][j] >= t[i][j + 1])) out.push({ kind: "removed", text: a[start + i++] });
      else out.push({ kind: "added", text: b[start + j++] });
    }
  }
  return [...out, ...a.slice(enda).map((text): DiffLine => ({ kind: "same", text }))];
}
