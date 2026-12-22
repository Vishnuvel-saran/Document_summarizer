import { apiBaseUrl, apiRequest, ApiError } from './api'
import type {
  ChatResponse,
  ConversationHistoryResponse,
  DocumentListResponse,
  DocumentEvidence,
  DocumentRecord,
  ExtractionResponse,
  ProcessingResponse,
  SummaryResponse,
  UploadResponse,
} from '../types/document'

const DOCUMENTS_PATH = '/api/v1/documents'

export async function listDocuments(accessToken: string): Promise<DocumentRecord[]> {
  const response = await apiRequest<DocumentListResponse>(
    DOCUMENTS_PATH,
    accessToken,
  )
  return response.documents
}

export function getDocument(
  accessToken: string,
  documentId: string,
): Promise<DocumentRecord> {
  return apiRequest(`${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}`, accessToken)
}

export function deleteDocument(
  accessToken: string,
  documentId: string,
): Promise<void> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}`,
    accessToken,
    { method: 'DELETE' },
  )
}

export function processDocument(
  accessToken: string,
  documentId: string,
): Promise<ProcessingResponse> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}/process`,
    accessToken,
    { method: 'POST' },
  )
}

export function getDocumentSummary(
  accessToken: string,
  documentId: string,
): Promise<SummaryResponse> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}/summary`,
    accessToken,
    { method: 'POST', body: JSON.stringify({ style: 'concise' }) },
  )
}

export function extractDocumentClauses(
  accessToken: string,
  documentId: string,
): Promise<ExtractionResponse> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}/extract`,
    accessToken,
    { method: 'POST' },
  )
}

export function getDocumentEvidence(
  accessToken: string,
  documentId: string,
  chunkId: string,
): Promise<DocumentEvidence> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}/chunks/${encodeURIComponent(chunkId)}`,
    accessToken,
  )
}

export function getDocumentChatHistory(
  accessToken: string,
  documentId: string,
): Promise<ConversationHistoryResponse> {
  return apiRequest(
    `${DOCUMENTS_PATH}/${encodeURIComponent(documentId)}/chat`,
    accessToken,
  )
}

export function askDocument(
  accessToken: string,
  documentId: string,
  conversationId: string | null,
  question: string,
): Promise<ChatResponse> {
  return apiRequest('/api/v1/chat/ask', accessToken, {
    method: 'POST',
    body: JSON.stringify({
      document_id: documentId,
      conversation_id: conversationId,
      question,
      retrieval_mode: 'hybrid',
    }),
  })
}

export function uploadDocument(
  accessToken: string,
  file: File,
  onProgress: (progress: number) => void,
): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const formData = new FormData()
    formData.append('file', file)
    xhr.open('POST', `${apiBaseUrl()}${DOCUMENTS_PATH}`)
    xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`)
    xhr.setRequestHeader('Accept', 'application/json')
    xhr.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100))
      }
    })
    xhr.addEventListener('load', () => {
      let payload: unknown
      try {
        payload = JSON.parse(xhr.responseText) as unknown
      } catch {
        reject(new ApiError('The upload service returned an invalid response.', xhr.status))
        return
      }
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(
          new ApiError(
            getUploadErrorMessage(payload, xhr.status),
            xhr.status,
          ),
        )
        return
      }
      resolve(payload as UploadResponse)
    })
    xhr.addEventListener('error', () => {
      reject(new ApiError('Could not connect to the document service.', 0))
    })
    xhr.addEventListener('abort', () => {
      reject(new ApiError('The upload was cancelled.', 0))
    })
    xhr.send(formData)
  })
}

function getUploadErrorMessage(payload: unknown, status: number): string {
  if (
    typeof payload === 'object' &&
    payload !== null &&
    'detail' in payload &&
    typeof payload.detail === 'string'
  ) {
    return payload.detail
  }
  return `Upload failed (${status}).`
}
