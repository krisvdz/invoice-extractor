export type InvoiceStatus = 'processing' | 'pending_review' | 'approved' | 'failed'

export interface LineItem {
  description: string
  quantity: string | null
  unit_price: string | null
  total: string | null
}

// Valores monetários viajam como string (Decimal no backend): evita erros de vírgula flutuante.
export interface InvoiceData {
  supplier_name: string | null
  supplier_tax_id: string | null
  invoice_number: string | null
  issue_date: string | null
  due_date: string | null
  currency: string | null
  subtotal: string | null
  tax_total: string | null
  total: string | null
  line_items: LineItem[]
}

export interface Invoice {
  id: string
  filename: string
  content_type: string
  status: InvoiceStatus
  data: InvoiceData | null
  warnings: string[]
  error: string | null
  created_at: string
  updated_at: string
  approved_at: string | null
}

export const STATUS_LABEL: Record<InvoiceStatus, string> = {
  processing: 'A processar',
  pending_review: 'Por rever',
  approved: 'Aprovada',
  failed: 'Falhou',
}
