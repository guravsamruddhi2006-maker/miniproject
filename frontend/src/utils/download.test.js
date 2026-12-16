import { describe, it, expect, vi, afterEach } from 'vitest'
import { saveBlob } from './download'

describe('saveBlob', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('saves the blob through a temporary download link', () => {
    const createObjectURL = vi.fn(() => 'blob:mock-url')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })

    let clickedLink = null
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function clickHandler() {
        clickedLink = this
      })

    const blob = new Blob(['%PDF-1.4'], { type: 'application/pdf' })
    const saved = saveBlob(blob, 'financial-audit-report-5-AAPL-2023.pdf')

    expect(saved).toBe(true)
    expect(createObjectURL).toHaveBeenCalledWith(blob)
    expect(click).toHaveBeenCalledTimes(1)
    expect(clickedLink.download).toBe('financial-audit-report-5-AAPL-2023.pdf')
    expect(clickedLink.href).toBe('blob:mock-url')
    // The link is removed again so it never lingers in the DOM.
    expect(document.querySelector('a[download]')).toBeNull()
  })

  it('returns false when object URLs are unavailable', () => {
    vi.stubGlobal('URL', {})

    expect(saveBlob(new Blob(['x']), 'report.csv')).toBe(false)
  })
})
