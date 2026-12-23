export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed' | 'deleting'
export type DocumentFileType = 'pdf' | 'docx'

export type DocumentRecord = {
  id: string
  filename: string
  file_type: DocumentFileType
  status: DocumentStatus
  created_at: string
  updated_at: string
  processing_error: string | null
}

export type DocumentListResponse = {
  documents: DocumentRecord[]
}

export type UploadResponse = {
  id: string
  filename: string
  file_type: DocumentFileType
  status: DocumentStatus
  extraction: {
    block_count: number
    warnings: string[]
  }
}

export type ProcessingResponse = {
  document_id: string
  status: DocumentStatus
  chunk_count: number
  embedding_model: string
  skipped: boolean
}

export type SummaryResponse = {
  document_id: string
  style: 'concise' | 'detailed'
  executive_summary: string
  findings: Array<{
    text: string
    category: string
    evidence: Array<{
      chunk_id: string
      page_number: number | null
      page_start: number | null
      page_end: number | null
      section_title: string | null
    }>
  }>
  limitations: string[]
  map_group_count: number
  reduction_level_count: number
}

export type SummaryEvidenceReference = SummaryResponse['findings'][number]['evidence'][number]

export type ExtractedClause = {
  category: string
  title: string
  clause_text: string
  explanation: string
  importance: 'low' | 'medium' | 'high'
  chunk_id: string
  page_number: number | null
}

export type ExtractionResponse = {
  document_id: string
  clauses: ExtractedClause[]
}

export type ChatCitation = {
  chunk_id: string
  page_number: number | null
  section_title: string | null
  quote: string
}

export type ChatResponse = {
  answer: string
  citations: ChatCitation[]
  insufficient_evidence: boolean
  conversation_id: string
  message_id: string
}

export type ConversationMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  evidence: ChatCitation[]
  created_at: string
}

export type ConversationHistoryResponse = {
  conversation_id: string | null
  messages: ConversationMessage[]
}

export type DocumentEvidence = {
  chunk_id: string
  document_id: string
  content: string
  page_number: number | null
  page_start: number | null
  page_end: number | null
  section_title: string | null
}
