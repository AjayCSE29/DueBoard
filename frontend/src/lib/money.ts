/**
 * Money at the display boundary.
 *
 * Authoritative amounts are integer paise. This module never converts paise to
 * floating-point rupees; it formats the integer rupee and paise components with
 * BigInt arithmetic so large values remain exact.
 *
 * The API contract is intentionally narrow: non-negative, safe integer paise.
 * Callers must not pass floats, numeric strings, `NaN`, or negative values.
 */

export const MAX_AMOUNT_PAISE = Number.MAX_SAFE_INTEGER

export class MoneyFormatError extends RangeError {
  constructor(message: string) {
    super(message)
    this.name = 'MoneyFormatError'
  }
}

const rupeeFormatter = new Intl.NumberFormat('en-IN', {
  maximumFractionDigits: 0,
  useGrouping: true,
})

export function formatPaise(paise: number): string {
  if (typeof paise !== 'number' || !Number.isFinite(paise)) {
    throw new MoneyFormatError('Amount must be a finite number of paise.')
  }

  if (!Number.isSafeInteger(paise)) {
    throw new MoneyFormatError('Amount must be a safe integer number of paise.')
  }

  if (paise < 0) {
    throw new MoneyFormatError('Amount must not be negative.')
  }

  const value = BigInt(paise)
  const rupees = value / 100n
  const fraction = value % 100n

  return `\u20B9${rupeeFormatter.format(rupees)}.${fraction.toString().padStart(2, '0')}`
}
