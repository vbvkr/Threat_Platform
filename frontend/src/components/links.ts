/** An internal address with the given filters. Empty values are left out. */
export function query(path: string, values: Record<string, string | number | boolean | null | undefined>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(values)) if (v !== undefined && v !== null && v !== "" && v !== false) q.set(k, String(v));
  const text = q.toString();
  return text ? `${path}?${text}` : path;
}

/** The page of the capture or live session that a record belongs to. */
export function contextHref(record: { capture_id?: string | null; session_id?: string | null }) {
  if (record.session_id) return `/monitoring/${record.session_id}`;
  return record.capture_id ? `/captures/${record.capture_id}` : undefined;
}

/** The API compares whole addresses, so a half typed one is not sent yet. */
export function wholeAddress(text: string | undefined): { value?: string; incomplete: boolean } {
  if (!text) return { incomplete: false };
  const v4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(text);
  const whole = v4 ? v4.slice(1).every((n) => Number(n) < 256) : /^[0-9a-f:.]*:[0-9a-f:.]*$/i.test(text) && (text.includes("::") || text.split(":").length === 8);
  return whole ? { value: text, incomplete: false } : { incomplete: true };
}
