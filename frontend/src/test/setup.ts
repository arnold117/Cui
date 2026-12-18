import "@testing-library/jest-dom/vitest"

// Tests store drafts in sessionStorage, the fallback resolveStorage() uses when localStorage is missing.
// Node 25+ puts a broken localStorage on globalThis (falls back, tests pass); Node 22 has jsdom's working one
// (drafts go to localStorage, tests fail). Pin the fallback so every Node version runs the same path.
Object.defineProperty(globalThis, "localStorage", { value: undefined, configurable: true })
