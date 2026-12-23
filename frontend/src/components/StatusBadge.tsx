import type { DocumentStatus } from '../types/document'

function StatusBadge({ status }: { status: DocumentStatus }) {
  const labels = {
    uploaded: 'Uploaded',
    processing: 'Processing',
    ready: 'Ready',
    failed: 'Failed',
    deleting: 'Deletion pending',
  }
  return (
    <span className={`status-pill status-${status}`}>
      <span className="status-dot" />
      {labels[status]}
    </span>
  )
}

export default StatusBadge
