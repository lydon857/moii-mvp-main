import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/**
 * cn(): className 合并 helper（shadcn/ui 习惯）
 * - clsx: 支持条件 className / object / array
 * - twMerge: 解决 tailwind class 冲突 (如 px-2 + px-4 取后者)
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
