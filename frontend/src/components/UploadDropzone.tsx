import { useRef, useState, type ChangeEvent, type DragEvent } from 'react'

const MAX_FILE_SIZE = 15 * 1024 * 1024

type UploadDropzoneProps = {
  onUpload: (
    file: File,
    onProgress: (progress: number) => void,
    onPhase: (phase: 'uploading' | 'processing') => void,
  ) => Promise<string | null>
}

function UploadDropzone({ onUpload }: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [progress, setProgress] = useState(0)
  const [phase, setPhase] = useState<'uploading' | 'processing'>('uploading')
  const [isBusy, setIsBusy] = useState(false)
  const [isDragging, setIsDragging] = useState(false)

  function chooseFile(candidate?: File) {
    if (!candidate) return
    const extension = candidate.name.split('.').pop()?.toLowerCase()
    if (!['pdf', 'docx'].includes(extension ?? '')) {
      setFile(null)
      setError('Choose a PDF or DOCX file.')
      return
    }
    if (candidate.size > MAX_FILE_SIZE) {
      setFile(null)
      setError('This file is larger than the 15 MB upload limit.')
      return
    }
    if (candidate.size === 0) {
      setFile(null)
      setError('This file is empty. Choose another document.')
      return
    }
    setError(null)
    setProgress(0)
    setFile(candidate)
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    chooseFile(event.target.files?.[0])
    event.target.value = ''
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(false)
    chooseFile(event.dataTransfer.files[0])
  }

  async function startUpload() {
    if (!file || isBusy) return
    setIsBusy(true)
    setError(null)
    setPhase('uploading')
    try {
      const processingNotice = await onUpload(
        file,
        setProgress,
        (nextPhase) => {
          setPhase(nextPhase)
          if (nextPhase === 'processing') setProgress(100)
        },
      )
      setFile(null)
      setProgress(0)
      setError(processingNotice)
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : 'Upload failed. Please try again.',
      )
    } finally {
      setIsBusy(false)
    }
  }

  return (
    <section className={`upload-card ${isDragging ? 'dragging' : ''}`}>
      <div className="upload-card-heading">
        <div>
          <p className="eyebrow">ADD TO YOUR LIBRARY</p>
          <h2>Upload a document</h2>
        </div>
        <span className="upload-lock" aria-label="Private upload">⌑</span>
      </div>
      <div
        className="dropzone"
        onDragEnter={(event) => {
          event.preventDefault()
          setIsDragging(true)
        }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={(event) => {
          const nextTarget = event.relatedTarget
          if (!(nextTarget instanceof Node) || !event.currentTarget.contains(nextTarget)) {
            setIsDragging(false)
          }
        }}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          className="visually-hidden"
          id="document-file"
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={handleInputChange}
          disabled={isBusy}
        />
        <span className="upload-cloud" aria-hidden="true">↑</span>
        <p className="dropzone-title">
          Drag and drop your file here, or{' '}
          <button
            type="button"
            className="text-button"
            onClick={() => inputRef.current?.click()}
            disabled={isBusy}
          >
            browse
          </button>
        </p>
        <p className="dropzone-hint">PDF or DOCX · Maximum file size 15 MB</p>
      </div>
      {file && (
        <div className="selected-file">
          <span className="file-type-mark">{file.name.toLowerCase().endsWith('.pdf') ? 'PDF' : 'DOC'}</span>
          <div className="selected-file-info">
            <strong>{file.name}</strong>
            <span>{formatFileSize(file.size)}</span>
          </div>
          {!isBusy && (
            <button type="button" className="remove-file" onClick={() => setFile(null)} aria-label="Remove selected file">
              ×
            </button>
          )}
        </div>
      )}
      {isBusy && (
        <div className="upload-progress" aria-live="polite">
          <div className="progress-copy">
            <span>{phase === 'uploading' ? 'Uploading document' : 'Processing document'}</span>
            <span>{phase === 'uploading' ? `${progress}%` : 'Creating searchable insights…'}</span>
          </div>
          <div
            className="progress-track"
            role="progressbar"
            aria-label={phase === 'uploading' ? 'Upload progress' : 'Processing progress'}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={phase === 'uploading' ? progress : 100}
          >
            <span style={{ width: `${phase === 'uploading' ? progress : 100}%` }} />
          </div>
        </div>
      )}
      {error && (
        <div className="inline-alert upload-error" role="alert">
          <span>{error}</span>
          {file && <span>Check the file and retry; it has not been removed.</span>}
        </div>
      )}
      {file && (
        <button
          type="button"
          className="button button-primary upload-submit"
          onClick={() => void startUpload()}
          disabled={isBusy}
        >
          {isBusy ? (phase === 'uploading' ? 'Uploading…' : 'Processing…') : error ? 'Retry upload' : 'Upload document'}
          {!isBusy && <span aria-hidden="true">↑</span>}
        </button>
      )}
    </section>
  )
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default UploadDropzone
