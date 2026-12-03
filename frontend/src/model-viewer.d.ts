// Types for the <model-viewer> web component (loaded on demand by the Concept Lab viewer).
import type { DetailedHTMLProps, HTMLAttributes } from 'react'

export interface ModelViewerElement extends HTMLElement {
  canActivateAR: boolean
  activateAR(): Promise<void>
}

type ModelViewerAttributes = DetailedHTMLProps<HTMLAttributes<ModelViewerElement>, ModelViewerElement> & {
  src?: string
  alt?: string
  ar?: boolean
  'ar-modes'?: string
  'ar-scale'?: string
  'camera-controls'?: boolean
  'touch-action'?: string
  'shadow-intensity'?: string
  'camera-orbit'?: string
  'interaction-prompt'?: string
  exposure?: string
}

declare module 'react' {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements {
      'model-viewer': ModelViewerAttributes
    }
  }
}
