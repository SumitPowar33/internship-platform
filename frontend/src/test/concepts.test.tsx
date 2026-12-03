import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ConceptList, ConceptViewer } from '../pages/ConceptLab'
import { mockFetch, renderAt } from './helpers'

vi.mock('@google/model-viewer', () => ({}))

afterEach(() => vi.unstubAllGlobals())

const concept = {
  slug: 'rag', track_slug: 'generative-ai', track_title: 'Generative AI & LLM Apps', week_no: 7,
  title: 'How RAG answers your question', summary: 'See retrieval.', minutes: 5, model_url: '/models/rag.glb',
  supports_ar: true, supports_vr: false, is_published: true,
  steps: [
    { title: 'You ask a question', text: 'Plain text question.', position: '-0.27 0.17 0.01' },
    { title: 'The question becomes a vector', text: 'Numbers that capture meaning.', position: '-0.27 0.07 0.01' },
    { title: 'Find the closest notes', text: 'Nearest chunks in pgvector.', position: null },
  ],
}

describe('Concept Lab', () => {
  it('lists lessons with 3D/AR tags', async () => {
    mockFetch({ 'GET /concepts': [concept] })
    renderAt('/concepts', '/concepts', <ConceptList />)
    expect(await screen.findByText('How RAG answers your question')).toBeInTheDocument()
    expect(screen.getByText('AR')).toBeInTheDocument()
    expect(screen.queryByText('VR')).not.toBeInTheDocument()
  })

  it('steps through the lesson and jumps from numbered hotspots', async () => {
    mockFetch({ 'GET /concepts/rag': concept })
    const { container } = renderAt('/concepts/rag', '/concepts/:slug', <ConceptViewer />)
    expect(await screen.findByRole('heading', { name: 'You ask a question' })).toBeInTheDocument()
    expect(container.querySelector('model-viewer')?.getAttribute('src')).toBe('/models/rag.glb')
    expect(screen.getAllByRole('button', { name: /^Step \d/ })).toHaveLength(2) // only steps with a position
    await userEvent.click(screen.getByRole('button', { name: 'Next step' }))
    expect(screen.getByRole('heading', { name: 'The question becomes a vector' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Step 1: You ask a question' }))
    expect(screen.getByText('Step 1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Back' })).toBeDisabled()
  })

  it('keeps AR off until the device supports it, and offers the steps as text', async () => {
    mockFetch({ 'GET /concepts/rag': concept })
    renderAt('/concepts/rag', '/concepts/:slug', <ConceptViewer />)
    expect(await screen.findByRole('button', { name: 'View in AR' })).toBeDisabled()
    expect(screen.getByText('All steps as text')).toBeInTheDocument()
  })

  it('shows a friendly message for unknown lessons', async () => {
    mockFetch({})
    renderAt('/concepts/nope', '/concepts/:slug', <ConceptViewer />)
    expect(await screen.findByText('This lesson is not available.')).toBeInTheDocument()
  })
})
