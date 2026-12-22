import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { DocumentRecord, SummaryResponse } from './types/document'

vi.mock('./services/documentApi', () => ({
  askDocument: vi.fn(),
  extractDocumentClauses: vi.fn(),
  getDocument: vi.fn(),
  getDocumentChatHistory: vi.fn(),
  getDocumentEvidence: vi.fn(),
  getDocumentSummary: vi.fn(),
  deleteDocument: vi.fn(),
  listDocuments: vi.fn(),
  processDocument: vi.fn(),
  uploadDocument: vi.fn(),
}))

import * as documentApi from './services/documentApi'

const readyDocument: DocumentRecord = {
  id: 'doc-123',
  filename: 'sample.pdf',
  file_type: 'pdf',
  status: 'ready',
  created_at: '2026-12-20T12:00:00Z',
  updated_at: '2026-12-20T12:01:00Z',
  processing_error: null,
}

function authResponse() {
  return {
    ok: true,
    json: async () => ({
      access_token: 'test-access-token',
      refresh_token: 'test-refresh-token',
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { email: 'reader@example.com' },
    }),
  }
}

async function signIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/email address/i), 'reader@example.com')
  await user.type(await screen.findByLabelText(/password/i), 'test-password')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
  expect(await screen.findByRole('heading', { name: /your documents/i })).toBeInTheDocument()
}

beforeEach(() => {
  window.sessionStorage.clear()
  vi.stubEnv('VITE_SUPABASE_URL', 'https://example.supabase.co')
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', 'public-anon-key')
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(authResponse()))
  vi.mocked(documentApi.listDocuments).mockResolvedValue([])
  vi.mocked(documentApi.getDocument).mockResolvedValue(readyDocument)
  vi.mocked(documentApi.deleteDocument).mockResolvedValue()
  vi.mocked(documentApi.getDocumentChatHistory).mockResolvedValue({
    conversation_id: null,
    messages: [],
  })
  vi.mocked(documentApi.getDocumentEvidence).mockResolvedValue({
    chunk_id: 'chunk-1',
    document_id: readyDocument.id,
    content: 'Payment is due monthly. The tenant must give thirty days notice.',
    page_number: 4,
    page_start: 4,
    page_end: 4,
    section_title: 'Terms',
  })
  vi.mocked(documentApi.getDocumentSummary).mockResolvedValue({
    document_id: readyDocument.id,
    style: 'concise',
    executive_summary: 'A short overview of the document.',
    findings: [],
    limitations: [],
    map_group_count: 1,
    reduction_level_count: 0,
  })
  vi.mocked(documentApi.extractDocumentClauses).mockResolvedValue({
    document_id: readyDocument.id,
    clauses: [],
  })
  vi.mocked(documentApi.processDocument).mockResolvedValue({
    document_id: readyDocument.id,
    status: 'ready',
    chunk_count: 3,
    embedding_model: 'test-model',
    skipped: false,
  })
})

afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  window.sessionStorage.clear()
})

describe('Document Intelligence workspace', () => {
  it('authenticates and loads the owner-scoped document dashboard', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)

    expect(await screen.findByRole('button', { name: /open sample\.pdf, ready/i })).toBeInTheDocument()
    expect(documentApi.listDocuments).toHaveBeenCalledWith('test-access-token')
    expect(window.sessionStorage.getItem('document-intelligence-auth')).toContain(
      'test-access-token',
    )
  })

  it('renders the My Documents page with refresh and confirmed delete actions', async () => {
    const updatedDocument = { ...readyDocument, status: 'failed' as const }
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    vi.mocked(documentApi.getDocument).mockResolvedValue(updatedDocument)
    vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(screen.getByRole('button', { name: /my documents/i }))

    expect(await screen.findByRole('heading', { name: 'My documents' })).toBeInTheDocument()
    const documentRow = screen.getByRole('article')
    await user.click(within(documentRow).getByRole('button', { name: /refresh status for sample\.pdf/i }))
    expect(await within(documentRow).findByText('Failed')).toBeInTheDocument()
    expect(documentApi.getDocument).toHaveBeenCalledWith('test-access-token', 'doc-123')

    await user.click(within(documentRow).getByRole('button', { name: /delete sample\.pdf/i }))
    expect(window.confirm).toHaveBeenCalled()
    expect(documentApi.deleteDocument).toHaveBeenCalledWith('test-access-token', 'doc-123')
    expect(await screen.findByRole('heading', { name: 'No documents yet' })).toBeInTheDocument()
  })

  it('shows a useful empty state in My Documents with an upload next step', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([])
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(screen.getByRole('button', { name: /my documents/i }))

    expect(await screen.findByRole('heading', { name: 'No documents yet' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /go to upload/i }))
    expect(screen.getByRole('heading', { name: /your documents/i })).toBeInTheDocument()
    expect(document.querySelector('#document-file')).toBeInTheDocument()
  })

  it('opens a document workspace and calls the real summary service boundary', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))

    expect(await screen.findByRole('heading', { name: 'sample.pdf' })).toBeInTheDocument()
    const workspaceTabs = within(screen.getByRole('tablist', { name: /document workspace/i }))
    expect(workspaceTabs.getByRole('tab', { name: /summary/i })).toBeEnabled()
    await user.click(workspaceTabs.getByRole('tab', { name: /summary/i }))

    expect(await screen.findByText('A short overview of the document.')).toBeInTheDocument()
    expect(documentApi.getDocument).toHaveBeenCalledWith('test-access-token', 'doc-123')
    expect(documentApi.getDocumentSummary).toHaveBeenCalledWith('test-access-token', 'doc-123')
  })

  it('opens the source chunk from a summary finding', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    vi.mocked(documentApi.getDocumentSummary).mockResolvedValue({
      document_id: readyDocument.id,
      style: 'concise',
      executive_summary: 'Payment is due monthly.',
      findings: [{
        text: 'The payment is monthly.',
        category: 'obligation',
        evidence: [{
          chunk_id: 'chunk-1',
          page_number: 4,
          page_start: 4,
          page_end: 4,
          section_title: 'Terms',
        }],
      }],
      limitations: [],
      map_group_count: 1,
      reduction_level_count: 0,
    })
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))
    const workspaceTabs = within(await screen.findByRole('tablist', { name: /document workspace/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /summary/i }))
    await user.click(await screen.findByRole('button', { name: /view source.*page 4/i }))

    expect(await screen.findByRole('heading', { name: /supporting evidence/i })).toBeInTheDocument()
    expect(documentApi.getDocumentEvidence).toHaveBeenCalledWith(
      'test-access-token',
      readyDocument.id,
      'chunk-1',
    )
    expect(document.querySelector('.evidence-source-text')).toHaveTextContent(
      'Payment is due monthly. The tenant must give thirty days notice.',
    )
  })

  it('opens and highlights the exact source quotation for an extracted clause', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    vi.mocked(documentApi.extractDocumentClauses).mockResolvedValue({
      document_id: readyDocument.id,
      clauses: [{
        category: 'termination',
        title: 'Notice period',
        clause_text: 'thirty days notice',
        explanation: 'Written notice is required.',
        importance: 'medium',
        chunk_id: 'chunk-1',
        page_number: 4,
      }],
    })
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))
    const workspaceTabs = within(await screen.findByRole('tablist', { name: /document workspace/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /key clauses/i }))
    await user.click(await screen.findByRole('button', { name: /view source/i }))

    expect(await screen.findByRole('heading', { name: /supporting evidence/i })).toBeInTheDocument()
    expect(document.querySelector('.evidence-source-text mark')?.textContent).toBe(
      'thirty days notice',
    )
    expect(documentApi.getDocumentEvidence).toHaveBeenCalledWith(
      'test-access-token',
      readyDocument.id,
      'chunk-1',
    )
  })

  it('loads persisted chat after opening the workspace and follows citations to evidence', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    vi.mocked(documentApi.getDocumentChatHistory).mockResolvedValue({
      conversation_id: 'conversation-1',
      messages: [
        {
          id: 'user-message-1',
          role: 'user',
          content: 'What is the notice period?',
          evidence: [],
          created_at: '2026-12-22T10:00:00Z',
        },
        {
          id: 'assistant-message-1',
          role: 'assistant',
          content: 'Thirty days notice.',
          evidence: [{
            chunk_id: 'chunk-1',
            page_number: 4,
            section_title: 'Terms',
            quote: 'thirty days notice',
          }],
          created_at: '2026-12-22T10:01:00Z',
        },
      ],
    })
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))
    const workspaceTabs = within(await screen.findByRole('tablist', { name: /document workspace/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /ask document/i }))

    expect(await screen.findByText('What is the notice period?')).toBeInTheDocument()
    expect(await screen.findByText('Thirty days notice.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /thirty days notice.*view source/i }))

    expect(await screen.findByRole('heading', { name: /supporting evidence/i })).toBeInTheDocument()
    expect(screen.getByText('thirty days notice').tagName).toBe('MARK')
    expect(documentApi.getDocumentChatHistory).toHaveBeenCalledWith(
      'test-access-token',
      readyDocument.id,
    )
  })

  it('sends follow-up questions using the restored conversation ID', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    vi.mocked(documentApi.getDocumentChatHistory).mockResolvedValue({
      conversation_id: 'conversation-1',
      messages: [],
    })
    vi.mocked(documentApi.askDocument).mockResolvedValue({
      answer: 'The notice period is thirty days.',
      citations: [],
      insufficient_evidence: false,
      conversation_id: 'conversation-1',
      message_id: 'assistant-message-2',
    })
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))
    const workspaceTabs = within(await screen.findByRole('tablist', { name: /document workspace/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /ask document/i }))
    await user.type(
      await screen.findByRole('textbox', { name: /ask a question about this document/i }),
      'What happens next?',
    )
    await user.click(screen.getByRole('button', { name: /send question/i }))

    await screen.findByText('The notice period is thirty days.')
    expect(documentApi.askDocument).toHaveBeenCalledWith(
      'test-access-token',
      readyDocument.id,
      'conversation-1',
      'What happens next?',
    )
  })

  it('keeps the chat composer editable while another analysis request is running', async () => {
    vi.mocked(documentApi.listDocuments).mockResolvedValue([readyDocument])
    let resolveSummary: (summary: SummaryResponse) => void = () => undefined
    vi.mocked(documentApi.getDocumentSummary).mockReturnValue(
      new Promise((resolve) => {
        resolveSummary = resolve
      }),
    )
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    await user.click(await screen.findByRole('button', { name: /open sample\.pdf, ready/i }))

    const workspaceTabs = within(await screen.findByRole('tablist', { name: /document workspace/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /summary/i }))
    await user.click(workspaceTabs.getByRole('tab', { name: /ask document/i }))

    const questionInput = screen.getByRole('textbox', { name: /ask a question about this document/i })
    expect(questionInput).toBeEnabled()
    await user.type(questionInput, 'What is the notice period?')
    expect(questionInput).toHaveValue('What is the notice period?')

    resolveSummary({
      document_id: readyDocument.id,
      style: 'concise',
      executive_summary: 'A short overview of the document.',
      findings: [],
      limitations: [],
      map_group_count: 1,
      reduction_level_count: 0,
    })
    await waitFor(() => expect(screen.queryByText('Working with your document…')).not.toBeInTheDocument())
    await user.click(workspaceTabs.getByRole('tab', { name: /summary/i }))
    expect(await screen.findByText('A short overview of the document.')).toBeInTheDocument()
  })

  it('uploads a PDF, processes it, and refreshes the dashboard list', async () => {
    const user = userEvent.setup()
    vi.mocked(documentApi.listDocuments)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([readyDocument])
    vi.mocked(documentApi.uploadDocument).mockImplementation(
      async (_token, _file, onProgress) => {
        onProgress(100)
        return {
          id: readyDocument.id,
          filename: readyDocument.filename,
          file_type: 'pdf',
          status: 'uploaded',
          extraction: { block_count: 2, warnings: [] },
        }
      },
    )

    render(<App />)
    await signIn(user)

    const input = document.querySelector<HTMLInputElement>('#document-file')
    expect(input).not.toBeNull()
    const pdf = new File(['%PDF contents'], 'agreement.pdf', { type: 'application/pdf' })
    fireEvent.change(input as HTMLInputElement, { target: { files: [pdf] } })
    await user.click(screen.getByRole('button', { name: /upload document/i }))

    expect(await screen.findByRole('button', { name: /open sample\.pdf, ready/i })).toBeInTheDocument()
    expect(documentApi.uploadDocument).toHaveBeenCalledWith(
      'test-access-token',
      pdf,
      expect.any(Function),
    )
    expect(documentApi.processDocument).toHaveBeenCalledWith('test-access-token', 'doc-123')
    await waitFor(() => expect(documentApi.listDocuments).toHaveBeenCalledTimes(2))
  })

  it('rejects unsupported files before making an API request', async () => {
    const user = userEvent.setup()

    render(<App />)
    await signIn(user)
    const input = document.querySelector<HTMLInputElement>('#document-file')
    expect(input).not.toBeNull()
    const textFile = new File(['not a document'], 'notes.txt', { type: 'text/plain' })
    fireEvent.change(input as HTMLInputElement, { target: { files: [textFile] } })

    expect(await screen.findByRole('alert')).toHaveTextContent('Choose a PDF or DOCX file.')
    expect(documentApi.uploadDocument).not.toHaveBeenCalled()
  })
})
