import type { DocumentRecord } from '../types/document'
import { formatDate } from '../utils/date'
import StatusBadge from './StatusBadge'

type DocumentCardProps = {
  document: DocumentRecord
  onOpen: (documentId: string) => void
  onRefreshStatus: (documentId: string) => void
  onDelete: (document: DocumentRecord) => void
  isRefreshing: boolean
  isDeleting: boolean
}

function DocumentCard({
  document,
  onOpen,
  onRefreshStatus,
  onDelete,
  isRefreshing,
  isDeleting,
}: DocumentCardProps) {
  const fileLabel = document.file_type === 'pdf' ? 'PDF' : 'DOC'
  return (
    <article className="document-card">
      <button
        type="button"
        className="document-card-open"
        onClick={() => onOpen(document.id)}
        aria-label={`Open ${document.filename}, ${document.status}`}
      >
        <span className={`document-file-icon file-${document.file_type}`}>{fileLabel}</span>
        <span className="document-card-copy">
          <strong title={document.filename}>{document.filename}</strong>
          <span>Added {formatDate(document.created_at)}</span>
        </span>
        <StatusBadge status={document.status} />
        <span className="document-card-arrow" aria-hidden="true">→</span>
      </button>
      <div className="document-card-actions">
        <button
          type="button"
          className="button button-quiet"
          onClick={() => onRefreshStatus(document.id)}
          disabled={isRefreshing || isDeleting}
          aria-label={`Refresh status for ${document.filename}`}
        >
          {isRefreshing ? 'Refreshing…' : 'Refresh status'}
        </button>
        <button
          type="button"
          className="button button-quiet button-danger"
          onClick={() => onDelete(document)}
          disabled={isRefreshing || isDeleting}
          aria-label={`Delete ${document.filename}`}
        >
          {isDeleting ? 'Deleting…' : 'Delete'}
        </button>
      </div>
    </article>
  )
}

export default DocumentCard
