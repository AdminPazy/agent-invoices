import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { Department } from "./types";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatCurrency(amount: number, currency: string): string {
  const safeCurrency = currency && currency.length === 3 ? currency : "EUR";
  return new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: safeCurrency,
    minimumFractionDigits: 2,
  }).format(amount);
}

export function formatDate(dateStr: string): string {
  if (!dateStr) return "";
  const date = new Date(dateStr);
  return date.toLocaleDateString("es-MX", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

const DEPARTMENT_COLORS: Record<Department, string> = {
  Marketing: "bg-purple-100 text-purple-800",
  Operaciones: "bg-blue-100 text-blue-800",
  Tecnología: "bg-emerald-100 text-emerald-800",
  Financiero: "bg-amber-100 text-amber-800",
  B2B: "bg-rose-100 text-rose-800",
  Ventas: "bg-orange-100 text-orange-800",
};

export function getDepartmentColor(department: Department): string {
  return DEPARTMENT_COLORS[department] ?? "bg-gray-100 text-gray-800";
}
