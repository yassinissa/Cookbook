import { expect, it } from 'vitest'

import { describeClient } from './describeClient'

it('names the browser and device, and leaves the rest alone', () => {
  const chrome =
    'via app · from 1.2.3.4 · Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36'
  expect(describeClient(chrome)).toBe('via app · from 1.2.3.4 · Chrome on Windows')
  // cut at 120 characters by the server, before "Safari"
  expect(
    describeClient(
      'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E1',
    ),
  ).toBe('Safari on iPhone')
  expect(describeClient('Snapshot "June" (12 dishes)')).toBe('Snapshot "June" (12 dishes)')
})
