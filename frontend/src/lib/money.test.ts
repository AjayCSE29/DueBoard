import { describe, expect, it } from 'vitest'

import { formatPaise, MAX_AMOUNT_PAISE, MoneyFormatError } from './money'

describe('formatPaise', () => {
  it('formats zero', () => {
    expect(formatPaise(0)).toBe('\u20B90.00')
  })

  it('formats one paise without floating-point conversion', () => {
    expect(formatPaise(1)).toBe('\u20B90.01')
  })

  it('formats whole rupees', () => {
    expect(formatPaise(100)).toBe('\u20B91.00')
    expect(formatPaise(5_000)).toBe('\u20B950.00')
    expect(formatPaise(100_000)).toBe('\u20B91,000.00')
  })

  it('formats values containing paise', () => {
    expect(formatPaise(123)).toBe('\u20B91.23')
    expect(formatPaise(12_345)).toBe('\u20B9123.45')
    expect(formatPaise(99_999)).toBe('\u20B9999.99')
  })

  it('uses Indian digit grouping', () => {
    expect(formatPaise(1_00_00_00_000)).toBe('\u20B91,00,00,000.00')
    expect(formatPaise(1_23_45_67_891)).toBe('\u20B91,23,45,678.91')
  })

  it('formats the maximum safe integer amount exactly', () => {
    expect(formatPaise(MAX_AMOUNT_PAISE)).toBe('\u20B99,00,71,99,25,47,409.91')
  })

  it('rejects negative amounts', () => {
    expect(() => formatPaise(-1)).toThrow(MoneyFormatError)
    expect(() => formatPaise(-1)).toThrow('negative')
  })

  it('rejects fractional paise', () => {
    expect(() => formatPaise(1.5)).toThrow(MoneyFormatError)
    expect(() => formatPaise(0.1 + 0.2)).toThrow(MoneyFormatError)
  })

  it('rejects non-finite values', () => {
    expect(() => formatPaise(Number.NaN)).toThrow(MoneyFormatError)
    expect(() => formatPaise(Number.POSITIVE_INFINITY)).toThrow(MoneyFormatError)
    expect(() => formatPaise(Number.NEGATIVE_INFINITY)).toThrow(MoneyFormatError)
  })

  it('rejects values outside the safe integer range', () => {
    expect(() => formatPaise(MAX_AMOUNT_PAISE + 1)).toThrow(MoneyFormatError)
    expect(() => formatPaise(Number.MAX_VALUE)).toThrow(MoneyFormatError)
  })

  it('rejects non-number input', () => {
    expect(() => formatPaise('100' as unknown as number)).toThrow(MoneyFormatError)
  })
})
