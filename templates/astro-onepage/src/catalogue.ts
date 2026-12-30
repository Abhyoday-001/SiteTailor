// The owner's long lists; read by their sections and by the pages they get when they are long.
import site from "./site.json";
interface Item { name: Record<string, string>; detail: Record<string, string>; price: string; photo: string | null }
export const groups = site.catalogue.groups as { name: Record<string, string>; items: Item[] }[];
export const long = groups.reduce((n, g) => n + g.items.length, 0) > 12;
export const register = site.register as { columns: Record<string, string[]>; rows: string[][] } | null;
export const longRegister = (register?.rows.length ?? 0) > 12;
