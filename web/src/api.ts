import type { Invoice, InvoiceData, InvoiceStatus } from './types'

const BASE = import.meta.env.VITE_API_URL ?? ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init)
  if (!response.ok) {
    let message = 'Ocorreu um erro inesperado'
    try {
      const body = await response.json()
      // FastAPI devolve string em erros de negócio e uma lista em erros de validação (422).
      message = typeof body.detail === 'string' ? body.detail : 'Alguns campos são inválidos'
    } catch {
      /* resposta sem corpo JSON */
    }
    throw new ApiError(response.status, message)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: body ? { 'Content-Type': 'application/json' } : undefined,
  body: body ? JSON.stringify(body) : undefined,
})

export const api = {
  list: (status?: InvoiceStatus) =>
    request<Invoice[]>(`/api/invoices${status ? `?status=${status}` : ''}`),
  get: (id: string) => request<Invoice>(`/api/invoices/${id}`),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<Invoice>('/api/invoices', { method: 'POST', body: form })
  },
  update: (id: string, data: InvoiceData) =>
    request<Invoice>(`/api/invoices/${id}`, json('PATCH', { data })),
  approve: (id: string) => request<Invoice>(`/api/invoices/${id}/approve`, json('POST')),
  retry: (id: string) => request<Invoice>(`/api/invoices/${id}/retry`, json('POST')),
  remove: (id: string) => request<void>(`/api/invoices/${id}`, json('DELETE')),
  fileUrl: (id: string) => `${BASE}/api/invoices/${id}/file`,
  exportUrl: () => `${BASE}/api/invoices/export.csv`,
}
