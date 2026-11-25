/** What the band above the prompt shows; null hides it. */
export type BandText = string | null

declare module 'claude-code' {
  interface PluginState {
    'greg-eta': { text: BandText }
  }
}
