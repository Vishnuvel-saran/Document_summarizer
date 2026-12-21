import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../services/api'
import {
  askDocument,
  extractDocumentClauses,
  getDocument,
  getDocumentSummary,
  processDocument,
} from '../services/documentApi'
import type {
  ChatResponse,
  DocumentRecord,
  ExtractedClause,
  SummaryResponse,
} from '../types/document'
import { formatDate } from '../utils/date'
import StatusBadge from '../components/StatusBadge'

type WorkspaceTab = 'overview' | 'summary' | 'clauses' | 'chat'

type DocumentWorkspaceProps = {
  accessToken: string
  documentId: string
  onUnauthorized: () => void
  onBack: () => void
}

type ChatTurn = {
  question: string
  response: ChatResponse
}

function DocumentWorkspace({
  accessToken,
  documentId,
  onUnauthorized,
  onBack,
}: DocumentWorkspaceProps) {
  const [document, setDocument] = useState<DocumentRecord | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<WorkspaceTab>('overview')
  const [isWorking, setIsWorking] = useState(false)
  const [isChatWorking, setIsChatWorking] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [summary, setSummary] = useState<SummaryResponse | null>(null)
  const [clauses, setClauses] = useState<ExtractedClause[] | null>(null)
  const [question, setQuestion] = useState('')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>([])

  const loadDocument = useCallback(async () => {
    try {
      setDocument(await getDocument(accessToken, documentId))
      setError(null)
    } catch (loadError) {
      if (loadError instanceof ApiError && loadError.status === 401) onUnauthorized()
      setError(loadError instanceof Error ? loadError.message : 'Could not load this document.')
    } finally {
      setIsLoading(false)
    }
  }, [accessToken, documentId, onUnauthorized])

  useEffect(() => {
    let active = true
    void getDocument(accessToken, documentId)
      .then((record) => {
        if (!active) return
        setDocument(record)
        setError(null)
      })
      .catch((loadError: unknown) => {
        if (!active) return
        if (loadError instanceof ApiError && loadError.status === 401) onUnauthorized()
        setError(loadError instanceof Error ? loadError.message : 'Could not load this document.')
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, documentId, onUnauthorized])

  async function runProcessing() {
    setIsWorking(true)
    setAnalysisError(null)
    try {
      await processDocument(accessToken, documentId)
      await loadDocument()
    } catch (processingError) {
      if (processingError instanceof ApiError && processingError.status === 401) {
        onUnauthorized()
      }
      setAnalysisError(
        processingError instanceof Error
          ? processingError.message
          : 'Document processing failed.',
      )
      await loadDocument()
    } finally {
      setIsWorking(false)
    }
  }

  async function showSummary() {
    setTab('summary')
    if (summary) return
    setIsWorking(true)
    setAnalysisError(null)
    try {
      setSummary(await getDocumentSummary(accessToken, documentId))
    } catch (summaryError) {
      if (summaryError instanceof ApiError && summaryError.status === 401) {
        onUnauthorized()
      }
      setAnalysisError(summaryError instanceof Error ? summaryError.message : 'Summary failed.')
    } finally {
      setIsWorking(false)
    }
  }

  async function showClauses() {
    setTab('clauses')
    if (clauses) return
    setIsWorking(true)
    setAnalysisError(null)
    try {
      const response = await extractDocumentClauses(accessToken, documentId)
      setClauses(response.clauses)
    } catch (clauseError) {
      if (clauseError instanceof ApiError && clauseError.status === 401) {
        onUnauthorized()
      }
      setAnalysisError(clauseError instanceof Error ? clauseError.message : 'Extraction failed.')
    } finally {
      setIsWorking(false)
    }
  }

  async function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const userQuestion = question.trim()
    if (!userQuestion || isChatWorking) return
    setIsChatWorking(true)
    setAnalysisError(null)
    try {
      const response = await askDocument(
        accessToken,
        documentId,
        conversationId,
        userQuestion,
      )
      setConversationId(response.conversation_id)
      setChatTurns((turns) => [...turns, { question: userQuestion, response }])
      setQuestion('')
    } catch (chatError) {
      if (chatError instanceof ApiError && chatError.status === 401) onUnauthorized()
      setAnalysisError(chatError instanceof Error ? chatError.message : 'Question failed.')
    } finally {
      setIsChatWorking(false)
    }
  }

  if (isLoading) {
    return (
      <div className="workspace-loading" aria-live="polite">
        <div className="document-skeleton" />
        <div className="document-skeleton" />
        <p>Opening document workspace…</p>
      </div>
    )
  }

  if (error || !document) {
    return (
      <section className="workspace-error">
        <button type="button" className="back-link" onClick={onBack}>← Back to documents</button>
        <div className="inline-alert" role="alert">{error ?? 'Document not found.'}</div>
        <button
          type="button"
          className="button button-secondary"
          onClick={() => {
            setError(null)
            void loadDocument()
          }}
        >
          Try again
        </button>
      </section>
    )
  }

  const isReady = document.status === 'ready'

  return (
    <div className="document-workspace-page">
      <button type="button" className="back-link" onClick={onBack}>← All documents</button>
      <section className="document-hero">
        <div className={`document-file-icon file-${document.file_type}`}>
          {document.file_type === 'pdf' ? 'PDF' : 'DOC'}
        </div>
        <div className="document-hero-copy">
          <div className="document-title-line">
            <h1>{document.filename}</h1>
            <StatusBadge status={document.status} />
          </div>
          <p>{document.file_type.toUpperCase()} document <span>·</span> Added {formatDate(document.created_at)}</p>
        </div>
        <button
          type="button"
          className="button button-quiet"
          onClick={() => {
            setError(null)
            void loadDocument()
          }}
        >
          <span aria-hidden="true">↻</span> Refresh status
        </button>
      </section>

      {document.status !== 'ready' && (
        <section className={`processing-banner processing-${document.status}`} aria-live="polite">
          <span className="processing-symbol">{document.status === 'failed' ? '!' : '◷'}</span>
          <div>
            <strong>
              {document.status === 'failed'
                ? 'Processing needs another try'
                : document.status === 'processing'
                  ? 'Your document is being processed'
                  : 'This document has not been processed yet'}
            </strong>
            <p>
              {document.processing_error
                ? `Processing code: ${document.processing_error}`
                : 'Summaries, clauses, and document Q&A become available when processing is complete.'}
            </p>
          </div>
          {document.status !== 'processing' && (
            <button type="button" className="button button-secondary" onClick={() => void runProcessing()} disabled={isWorking}>
              {isWorking ? 'Processing…' : document.status === 'failed' ? 'Retry processing' : 'Process document'}
            </button>
          )}
        </section>
      )}

      <nav className="workspace-tabs" aria-label="Document workspace">
        <button type="button" className={tab === 'overview' ? 'selected' : ''} onClick={() => setTab('overview')}>Overview</button>
        <button type="button" className={tab === 'summary' ? 'selected' : ''} disabled={!isReady} onClick={() => void showSummary()}>Summary</button>
        <button type="button" className={tab === 'clauses' ? 'selected' : ''} disabled={!isReady} onClick={() => void showClauses()}>Key clauses</button>
        <button type="button" className={tab === 'chat' ? 'selected' : ''} disabled={!isReady} onClick={() => setTab('chat')}>Ask document</button>
      </nav>

      {analysisError && <div className="inline-alert analysis-alert" role="alert">{analysisError}</div>}
      {isWorking && <p className="analysis-loading" aria-live="polite">Working with your document…</p>}

      {tab === 'overview' && (
        <section className="overview-panel">
          <div className="overview-heading">
            <div>
              <p className="eyebrow">DOCUMENT OVERVIEW</p>
              <h2>Choose how to explore this document</h2>
              <p>Each insight stays connected to the text it came from.</p>
            </div>
            <div className="overview-meta">
              <span>Uploaded</span><strong>{formatDate(document.created_at)}</strong>
              <span>Last updated</span><strong>{formatDate(document.updated_at)}</strong>
            </div>
          </div>
          <div className="analysis-cards">
            <button className="analysis-card" type="button" disabled={!isReady} onClick={() => void showSummary()}>
              <span className="analysis-card-icon icon-summary">✦</span>
              <span className="analysis-card-copy"><strong>Document summary</strong><span>Get a clear overview of the main ideas.</span></span>
              <span className="analysis-card-arrow" aria-hidden="true">→</span>
            </button>
            <button className="analysis-card" type="button" disabled={!isReady} onClick={() => void showClauses()}>
              <span className="analysis-card-icon icon-clauses">⌕</span>
              <span className="analysis-card-copy"><strong>Important clauses</strong><span>Review obligations, deadlines, and conditions.</span></span>
              <span className="analysis-card-arrow" aria-hidden="true">→</span>
            </button>
            <button className="analysis-card" type="button" disabled={!isReady} onClick={() => setTab('chat')}>
              <span className="analysis-card-icon icon-chat">↗</span>
              <span className="analysis-card-copy"><strong>Ask your document</strong><span>Ask questions and get evidence-backed answers.</span></span>
              <span className="analysis-card-arrow" aria-hidden="true">→</span>
            </button>
          </div>
        </section>
      )}

      {tab === 'summary' && (
        <section className="analysis-result-panel">
          <div className="section-heading">
            <div><p className="eyebrow">AI SUMMARY</p><h2>Document summary</h2></div>
            {!summary && !isWorking && <button className="button button-primary" type="button" onClick={() => void showSummary()}>Generate summary</button>}
          </div>
          {summary && (
            <>
              <p className="summary-lead">{summary.executive_summary}</p>
              <div className="summary-findings">
                {summary.findings.map((finding, index) => (
                  <article className="finding-row" key={`${finding.category}-${index}`}>
                    <span className="category-chip">{finding.category}</span>
                    <div><p>{finding.text}</p><small>{finding.evidence.map((item) => item.page_number ? `Page ${item.page_number}` : item.section_title).filter(Boolean).join(' · ')}</small></div>
                  </article>
                ))}
              </div>
              {summary.limitations.length > 0 && <p className="muted-copy">Limitations: {summary.limitations.join(' ')}</p>}
            </>
          )}
        </section>
      )}

      {tab === 'clauses' && (
        <section className="analysis-result-panel">
          <div className="section-heading">
            <div><p className="eyebrow">EVIDENCE-BACKED FINDINGS</p><h2>Important clauses</h2></div>
            {!clauses && !isWorking && <button className="button button-primary" type="button" onClick={() => void showClauses()}>Extract clauses</button>}
          </div>
          {clauses && clauses.length === 0 && <div className="empty-library compact-empty"><h3>No relevant clauses found</h3><p>The document did not contain clauses matching the extraction criteria.</p></div>}
          {clauses && clauses.map((clause, index) => <ClauseCard clause={clause} key={`${clause.chunk_id}-${index}`} />)}
        </section>
      )}

      {tab === 'chat' && (
        <section className="analysis-result-panel chat-panel">
          <p className="eyebrow">GROUNDED DOCUMENT Q&amp;A</p>
          <h2>Ask your document</h2>
          <p className="muted-copy">Answers use this document only and include source citations when evidence is available.</p>
          <div className="chat-turns" aria-live="polite">
            {chatTurns.map((turn, index) => (
              <div className="chat-turn" key={`${turn.response.message_id}-${index}`}>
                <p className="chat-question">{turn.question}</p>
                <div className="chat-answer">
                  <p>{turn.response.answer}</p>
                  {turn.response.citations.map((citation) => (
                    <blockquote key={`${citation.chunk_id}-${citation.quote}`}>
                      <p>“{citation.quote}”</p>
                      <cite>{citation.section_title ?? 'Document evidence'}{citation.page_number ? ` · Page ${citation.page_number}` : ''}</cite>
                    </blockquote>
                  ))}
                </div>
              </div>
            ))}
          </div>
          {isChatWorking && <p className="analysis-loading" aria-live="polite">Answering your question…</p>}
          <form className="chat-form" onSubmit={(event) => void submitQuestion(event)}>
            <label className="visually-hidden" htmlFor="document-question">Ask a question about this document</label>
            <input id="document-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask a question about this document…" disabled={isChatWorking} />
            <button type="submit" className="button button-primary" disabled={isChatWorking || !question.trim()} aria-label="Send question">{isChatWorking ? 'Asking…' : 'Ask'} <span aria-hidden="true">→</span></button>
          </form>
        </section>
      )}
    </div>
  )
}

function ClauseCard({ clause }: { clause: ExtractedClause }) {
  return (
    <article className="clause-card">
      <div className="clause-heading">
        <div><span className="category-chip">{clause.category}</span><h3>{clause.title}</h3></div>
        <span className={`importance-pill importance-${clause.importance}`}>{clause.importance} importance</span>
      </div>
      <blockquote>{clause.clause_text}</blockquote>
      <p>{clause.explanation}</p>
      <small>{clause.page_number ? `Page ${clause.page_number}` : 'Source document'} · Evidence {clause.chunk_id.slice(0, 8)}</small>
    </article>
  )
}

export default DocumentWorkspace
