/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_MAP_STYLE_DARK?: string
  readonly VITE_MAP_STYLE_LIGHT?: string
  /** Set by the end-to-end tests: exposes the map for them to inspect. */
  readonly VITE_E2E?: string
}
