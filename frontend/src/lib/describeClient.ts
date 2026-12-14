/** "Mozilla/5.0 (Windows NT 10.0; …) … Chrome/143.0" → "Chrome on Windows",
 *  wherever it sits in an activity line. The log keeps the full text. */
export function describeClient(text: string): string {
  return text.replace(/Mozilla\/5\.0 \(.*$/, (ua) => {
    const browser = /Edg/.test(ua)
      ? 'Edge'
      : /Firefox|FxiOS/.test(ua)
        ? 'Firefox'
        : /Chrome|CriOS/.test(ua)
          ? 'Chrome'
          : /Version\/|Safari/.test(ua)
            ? 'Safari'
            : ''
    const device = /iPhone/.test(ua)
      ? 'iPhone'
      : /iPad/.test(ua)
        ? 'iPad'
        : /Android/.test(ua)
          ? 'Android'
          : /Windows/.test(ua)
            ? 'Windows'
            : /Macintosh/.test(ua)
              ? // Safari on an iPad calls itself a Mac
                browser === 'Safari' ? 'Mac or iPad' : 'Mac'
              : /Linux/.test(ua)
                ? 'Linux'
                : ''
    return browser && device ? `${browser} on ${device}` : browser || device || ua
  })
}
