import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError } from '../services/api'
import {
  deleteDocument,
  getDocument,
  listDocuments,
  processDocument,
  uploadDocument,
} from '../services/documentApi'
import type { DocumentRecord } from '../types/document'
import DocumentCard from '../components/DocumentCard'
import UploadDropzone from '../components/UploadDropzone'

type DashboardProps = {
  accessToken: string
  onUnauthorized: () => void
  onOpenDocument: (documentId: string) => void
  view?: 'dashboard' | 'documents'
  onNavigateToDashboard: () => void
}

function Dashboard({
  accessToken,
  onUnauthorized,
  onOpenDocument,
  view = 'dashboard',
  onNavigateToDashboard,
}: DashboardProps) {
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [refreshingDocumentId, setRefreshingDocumentId] = useState<string | null>(null)
  const [deletingDocumentId, setDeletingDocumentId] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const refreshDocuments = useCallback(async () => {
    setIsRefreshing(true)
    try {
      setDocuments(await listDocuments(accessToken))
      setLoadError(null)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onUnauthorized()
      setLoadError(error instanceof Error ? error.message : 'Could not load documents.')
    } finally {
      setIsLoading(false)
      setIsRefreshing(false)
    }
  }, [accessToken, onUnauthorized])

  useEffect(() => {
    let active = true
    void listDocuments(accessToken)
      .then((records) => {
        if (!active) return
        setDocuments(records)
        setLoadError(null)
      })
      .catch((error: unknown) => {
        if (!active) return
        if (error instanceof ApiError && error.status === 401) onUnauthorized()
        setLoadError(error instanceof Error ? error.message : 'Could not load documents.')
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, onUnauthorized])

  const stats = useMemo(() => ({
    total: documents.length,
    ready: documents.filter((document) => document.status === 'ready').length,
    active: documents.filter((document) =>
      document.status === 'uploaded' || document.status === 'processing',
    ).length,
  }), [documents])

  async function refreshDocumentStatus(documentId: string) {
    setRefreshingDocumentId(documentId)
    setActionError(null)
    try {
      const current = await getDocument(accessToken, documentId)
      setDocuments((items) => items.map((item) => item.id === documentId ? current : item))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onUnauthorized()
      setActionError(error instanceof Error ? error.message : 'Could not refresh document status.')
    } finally {
      setRefreshingDocumentId(null)
    }
  }

  async function removeDocument(document: DocumentRecord) {
    const confirmed = window.confirm(
      `Delete "${document.filename}" and its stored document data? This cannot be undone.`,
    )
    if (!confirmed) return

    setDeletingDocumentId(document.id)
    setActionError(null)
    try {
      await deleteDocument(accessToken, document.id)
      setDocuments((items) => items.filter((item) => item.id !== document.id))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onUnauthorized()
      setActionError(error instanceof Error ? error.message : 'Could not delete the document.')
    } finally {
      setDeletingDocumentId(null)
    }
  }

  async function handleUpload(
    file: File,
    onProgress: (progress: number) => void,
    onPhase: (phase: 'uploading' | 'processing') => void,
  ): Promise<string | null> {
    let uploadedId: string | null = null
    try {
      const uploaded = await uploadDocument(accessToken, file, onProgress)
      uploadedId = uploaded.id
      onPhase('processing')
      try {
        await processDocument(accessToken, uploaded.id)
        return null
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) onUnauthorized()
        return `The file was uploaded, but processing did not finish: ${error instanceof Error ? error.message : 'processing failed'}. Open it from your library to retry processing.`
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onUnauthorized()
      throw error
    } finally {
      if (uploadedId) await refreshDocuments()
    }
  }

  return (
    <div className="dashboard-page">
      <section className="dashboard-welcome">
        <div>
          <p className="eyebrow">{view === 'documents' ? 'YOUR LIBRARY' : 'YOUR WORKSPACE'}</p>
          <h1>{view === 'documents' ? 'My documents' : 'Your documents'}</h1>
          <p>
            {view === 'documents'
              ? 'Browse your files, refresh processing status, or remove documents you no longer need.'
              : 'Upload and understand your documents with AI-powered insights.'}
          </p>
        </div>
        {view === 'dashboard' && (
          <div className="welcome-illustration" aria-hidden="true">
            <span className="illustration-sheet sheet-back" />
            <span className="illustration-sheet sheet-front">
              <i /><i /><i />
            </span>
            <span className="illustration-spark">✦</span>
          </div>
        )}
      </section>

      {view === 'dashboard' && <section className="stat-grid" aria-label="Document overview">
        <article className="stat-card">
          <span className="stat-icon stat-icon-violet">▤</span>
          <span className="stat-copy"><span>Total documents</span><strong>{isLoading ? '—' : stats.total}</strong></span>
          <span className="stat-footnote">In your workspace</span>
        </article>
        <article className="stat-card">
          <span className="stat-icon stat-icon-green">✓</span>
          <span className="stat-copy"><span>Ready to explore</span><strong>{isLoading ? '—' : stats.ready}</strong></span>
          <span className="stat-footnote">Insights available</span>
        </article>
        <article className="stat-card">
          <span className="stat-icon stat-icon-amber">◷</span>
          <span className="stat-copy"><span>In progress</span><strong>{isLoading ? '—' : stats.active}</strong></span>
          <span className="stat-footnote">Uploaded or processing</span>
        </article>
      </section>}

      {view === 'dashboard' && <UploadDropzone onUpload={handleUpload} />}

      <section className="recent-section">
        <div className="section-heading">
          <div>
            <p className="eyebrow">YOUR LIBRARY</p>
            <h2>{view === 'documents' ? 'All documents' : 'Recent documents'} <span className="count-chip">{isLoading ? '…' : stats.total}</span></h2>
          </div>
          <button
            type="button"
            className="button button-quiet"
            onClick={() => {
              setLoadError(null)
              setIsLoading(true)
              void refreshDocuments()
            }}
            disabled={isRefreshing}
          >
            <span aria-hidden="true">↻</span> {isRefreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>

        {actionError && (
          <div className="inline-alert" role="alert">
            <span>{actionError}</span>
            <button type="button" className="text-button" onClick={() => setActionError(null)}>Dismiss</button>
          </div>
        )}
        {loadError && (
          <div className="inline-alert" role="alert">
            <span>{loadError}</span>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setLoadError(null)
                void refreshDocuments()
              }}
            >
              Try again
            </button>
          </div>
        )}

        {isLoading ? (
          <div className="document-list" aria-label="Loading documents">
            {[0, 1, 2].map((item) => <div className="document-skeleton" key={item} />)}
          </div>
        ) : loadError ? null : documents.length === 0 ? (
          <div className="empty-library">
            <span className="empty-icon" aria-hidden="true">▤</span>
            <h3>{view === 'documents' ? 'No documents yet' : 'Your library is ready for its first document'}</h3>
            <p>
              {view === 'documents'
                ? 'Documents you upload will appear here. Add a PDF or DOCX to get started.'
                : 'Upload a PDF or DOCX above to get started with summaries, clauses, and document Q&A.'}
            </p>
            {view === 'documents' && (
              <button type="button" className="button button-primary empty-action" onClick={onNavigateToDashboard}>
                Go to upload
              </button>
            )}
          </div>
        ) : (
          <div className="document-list" aria-label="Your documents">
            {documents.map((document) => (
              <DocumentCard
                key={document.id}
                document={document}
                onOpen={onOpenDocument}
                onRefreshStatus={(documentId) => void refreshDocumentStatus(documentId)}
                onDelete={(item) => void removeDocument(item)}
                isRefreshing={refreshingDocumentId === document.id}
                isDeleting={deletingDocumentId === document.id}
              />
            ))}
          </div>
        )}
      </section>
      <p className="privacy-note"><span className="secure-dot" /> Documents are private to your account.</p>
    </div>
  )
}

export default Dashboard
