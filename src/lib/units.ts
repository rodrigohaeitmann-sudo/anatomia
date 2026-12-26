/** Lengths as the app writes them: mm up to 10 cm, then cm. */
export function lengthText(mm: number): string {
  if (mm < 99.5) return `${mm.toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mm`;
  return `${(mm / 10).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} cm`;
}
