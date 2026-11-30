import '@testing-library/jest-dom/vitest'
import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

/**
 * Node 26 exposes an experimental `localStorage` global and the jsdom
 * environment used by Vitest 2 does not install one. Provide a small
 * in-memory Storage implementation so application code can keep using the
 * browser API unchanged.
 */
class MemoryStorage {
  constructor() {
    this.store = new Map()
  }

  get length() {
    return this.store.size
  }

  key(index) {
    return Array.from(this.store.keys())[index] ?? null
  }

  getItem(key) {
    const normalized = String(key)
    return this.store.has(normalized) ? this.store.get(normalized) : null
  }

  setItem(key, value) {
    this.store.set(String(key), String(value))
  }

  removeItem(key) {
    this.store.delete(String(key))
  }

  clear() {
    this.store.clear()
  }
}

const storage = new MemoryStorage()

if (typeof window !== 'undefined' && !window.localStorage) {
  Object.defineProperty(window, 'localStorage', {
    value: storage,
    configurable: true,
  })
}

if (!globalThis.localStorage) {
  Object.defineProperty(globalThis, 'localStorage', {
    value: storage,
    configurable: true,
  })
}

afterEach(() => {
  cleanup()
  globalThis.localStorage.clear()
  vi.unstubAllGlobals()
})
