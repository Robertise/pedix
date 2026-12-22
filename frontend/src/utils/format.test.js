import { describe, it, expect } from 'vitest'
import { formatDate } from './format'

describe('formatDate', () => {
  it('writes the date in the language of the page, on the day that was entered', () => {
    expect(formatDate('2024-06-01', 'en')).toBe('June 1, 2024')
    expect(formatDate('2024-06-01', 'vi')).toMatch(/^1 tháng 6, 2024$/)
  })
  it('leaves what is not a date as it is', () => {
    expect(formatDate('', 'en')).toBe('')
    expect(formatDate('soon', 'en')).toBe('soon')
  })
})
