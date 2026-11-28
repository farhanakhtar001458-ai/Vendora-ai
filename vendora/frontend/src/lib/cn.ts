import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

/** Merge conditional Tailwind class names without duplicate-property clashes. */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
