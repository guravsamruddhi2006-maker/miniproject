/**
 * Browser download helper for binary API responses.
 *
 * The export endpoints require an `Authorization` header, so the files are
 * fetched by the API client as a Blob and saved through a temporary object URL
 * instead of a plain `<a href>` (which could not send the JWT).
 */

export function saveBlob(blob, filename) {
  const urlApi = typeof URL !== 'undefined' ? URL : null
  if (
    !urlApi ||
    typeof urlApi.createObjectURL !== 'function' ||
    typeof document === 'undefined'
  ) {
    return false
  }

  const objectUrl = urlApi.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  link.rel = 'noopener'
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()

  const revoke = () => {
    if (typeof urlApi.revokeObjectURL === 'function') {
      urlApi.revokeObjectURL(objectUrl)
    }
  }
  if (typeof setTimeout === 'function') {
    setTimeout(revoke, 0)
  } else {
    revoke()
  }

  return true
}
