import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const merge = extendTailwindMerge({ extend: { classGroups: { "font-size": [{ text: ["2xs", "xs", "sm"] }] } } });

export function cn(...inputs: ClassValue[]) {
  return merge(clsx(inputs));
}
