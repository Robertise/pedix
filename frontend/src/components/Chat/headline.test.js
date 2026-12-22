import { describe, it, expect } from 'vitest'
import { splitHeadline } from './headline'

describe('splitHeadline', () => {
  it('takes the opening bold sentence as the title and leaves the rest', () => {
    expect(splitHeadline('**Your baby should see a doctor within 24 hours.** You did the right thing.'))
      .toEqual({ headline: 'Your baby should see a doctor within 24 hours', body: 'You did the right thing.' })
    expect(splitHeadline('⚠️ **Phát hiện dấu hiệu cấp cứu: co giật**\n\nGọi 115.'))
      .toEqual({ headline: 'Phát hiện dấu hiệu cấp cứu: co giật', body: 'Gọi 115.' })
    expect(splitHeadline('**Nên đi khám hôm nay**. Cho bé bú thêm.')).toEqual({ headline: 'Nên đi khám hôm nay', body: 'Cho bé bú thêm.' })
  })

  it('never cuts a sentence in half: other text stays whole', () => {
    for (const text of ['**See a doctor** within 24 hours.', 'Your baby **needs care now.** Go.', 'No bold at all.', '**Temp 38**.5 °C is a fever.', '']) {
      expect(splitHeadline(text)).toEqual({ headline: null, body: text })
    }
    expect(splitHeadline(null)).toEqual({ headline: null, body: '' })
  })
})
