import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import StatusBadge from '../components/StatusBadge'
import type { Invoice, InvoiceData, LineItem } from '../types'

const FIELDS: { key: keyof Omit<InvoiceData, 'line_items'>; label: string; type?: string }[] = [
  { key: 'supplier_name', label: 'Fornecedor' },
  { key: 'supplier_tax_id', label: 'NIF / VAT' },
  { key: 'invoice_number', label: 'Nº da fatura' },
  { key: 'issue_date', label: 'Data de emissão', type: 'date' },
  { key: 'due_date', label: 'Data de vencimento', type: 'date' },
  { key: 'currency', label: 'Moeda (ex.: EUR)' },
  { key: 'subtotal', label: 'Subtotal' },
  { key: 'tax_total', label: 'Impostos' },
  { key: 'total', label: 'Total' },
]

const emptyToNull = (value: string) => (value.trim() === '' ? null : value.trim())

function cleanData(data: InvoiceData): InvoiceData {
  return {
    ...data,
    supplier_name: emptyToNull(data.supplier_name ?? ''),
    supplier_tax_id: emptyToNull(data.supplier_tax_id ?? ''),
    invoice_number: emptyToNull(data.invoice_number ?? ''),
    issue_date: emptyToNull(data.issue_date ?? ''),
    due_date: emptyToNull(data.due_date ?? ''),
    currency: emptyToNull(data.currency ?? '')?.toUpperCase() ?? null,
    subtotal: emptyToNull(data.subtotal ?? ''),
    tax_total: emptyToNull(data.tax_total ?? ''),
    total: emptyToNull(data.total ?? ''),
    line_items: data.line_items.map((line) => ({
      description: line.description,
      quantity: emptyToNull(line.quantity ?? ''),
      unit_price: emptyToNull(line.unit_price ?? ''),
      total: emptyToNull(line.total ?? ''),
    })),
  }
}

export default function ReviewPage() {
  const { id = '' } = useParams()
  const { data: invoice, isPending, error } = useQuery({
    queryKey: ['invoice', id],
    queryFn: () => api.get(id),
    refetchInterval: (query) => (query.state.data?.status === 'processing' ? 2000 : false),
  })

  if (isPending) return <p>A carregar…</p>
  if (error || !invoice) {
    return (
      <p className="errors" role="alert">
        Fatura não encontrada. <Link to="/">Voltar à lista</Link>
      </p>
    )
  }
  // `key` recria o formulário quando os dados mudam no servidor (ex.: fim da extração).
  return <ReviewForm key={invoice.updated_at} invoice={invoice} />
}

function ReviewForm({ invoice }: { invoice: Invoice }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [form, setForm] = useState<InvoiceData | null>(invoice.data)

  const locked = invoice.status === 'approved' || invoice.status === 'processing'

  const refresh = (updated: Invoice) => {
    queryClient.setQueryData(['invoice', invoice.id], updated)
    queryClient.invalidateQueries({ queryKey: ['invoices'] })
  }

  const save = useMutation({
    mutationFn: () => api.update(invoice.id, cleanData(form!)),
    onSuccess: refresh,
  })
  const approve = useMutation({
    mutationFn: async () => {
      // Guarda primeiro, para aprovar exatamente o que está no ecrã.
      await api.update(invoice.id, cleanData(form!))
      return api.approve(invoice.id)
    },
    onSuccess: refresh,
  })
  const retry = useMutation({ mutationFn: () => api.retry(invoice.id), onSuccess: refresh })
  const remove = useMutation({
    mutationFn: () => api.remove(invoice.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      navigate('/')
    },
  })

  const mutationError = [save, approve, retry, remove].find((m) => m.error)?.error

  function setField(key: (typeof FIELDS)[number]['key'], value: string) {
    setForm((current) => (current ? { ...current, [key]: value } : current))
  }

  function setLine(index: number, patch: Partial<LineItem>) {
    setForm((current) =>
      current
        ? {
            ...current,
            line_items: current.line_items.map((l, i) => (i === index ? { ...l, ...patch } : l)),
          }
        : current,
    )
  }

  const isImage = invoice.content_type.startsWith('image/')

  return (
    <>
      <div className="toolbar">
        <div>
          <Link to="/">← Faturas</Link>
          <h1>{invoice.filename}</h1>
        </div>
        <StatusBadge status={invoice.status} />
      </div>

      <div className="review">
        <section className="preview">
          {isImage ? (
            <img src={api.fileUrl(invoice.id)} alt={`Fatura ${invoice.filename}`} />
          ) : (
            <iframe src={api.fileUrl(invoice.id)} title={`Fatura ${invoice.filename}`} />
          )}
        </section>

        <section className="form-panel">
          {invoice.status === 'processing' && <p className="info">A extrair dados com IA…</p>}

          {invoice.status === 'failed' && (
            <div className="errors" role="alert">
              <p>A extração falhou: {invoice.error}</p>
              <button className="btn" onClick={() => retry.mutate()} disabled={retry.isPending}>
                Tentar de novo
              </button>
            </div>
          )}

          {invoice.warnings.length > 0 && (
            <ul className="warnings" aria-label="Avisos">
              {invoice.warnings.map((warning) => (
                <li key={warning}>⚠ {warning}</li>
              ))}
            </ul>
          )}

          {form && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                save.mutate()
              }}
            >
              <div className="grid">
                {FIELDS.map(({ key, label, type }) => (
                  <label key={key}>
                    {label}
                    <input
                      type={type ?? 'text'}
                      value={form[key] ?? ''}
                      disabled={locked}
                      onChange={(e) => setField(key, e.target.value)}
                    />
                  </label>
                ))}
              </div>

              <h2>Linhas</h2>
              <table className="table lines">
                <thead>
                  <tr>
                    <th>Descrição</th>
                    <th>Qtd.</th>
                    <th>Preço unit.</th>
                    <th>Total</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {form.line_items.map((line, index) => (
                    <tr key={index}>
                      <td>
                        <input
                          aria-label={`Descrição da linha ${index + 1}`}
                          value={line.description}
                          disabled={locked}
                          onChange={(e) => setLine(index, { description: e.target.value })}
                        />
                      </td>
                      {(['quantity', 'unit_price', 'total'] as const).map((field) => (
                        <td key={field}>
                          <input
                            aria-label={`${field} da linha ${index + 1}`}
                            value={line[field] ?? ''}
                            disabled={locked}
                            onChange={(e) => setLine(index, { [field]: e.target.value })}
                          />
                        </td>
                      ))}
                      <td>
                        <button
                          type="button"
                          className="link"
                          disabled={locked}
                          onClick={() =>
                            setForm({ ...form, line_items: form.line_items.filter((_, i) => i !== index) })
                          }
                          aria-label={`Remover linha ${index + 1}`}
                        >
                          ✕
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <button
                type="button"
                className="btn"
                disabled={locked}
                onClick={() =>
                  setForm({
                    ...form,
                    line_items: [
                      ...form.line_items,
                      { description: '', quantity: null, unit_price: null, total: null },
                    ],
                  })
                }
              >
                + Adicionar linha
              </button>

              {mutationError && (
                <p className="errors" role="alert">
                  {mutationError.message}
                </p>
              )}

              <div className="actions">
                <button type="submit" className="btn" disabled={locked || save.isPending}>
                  {save.isPending ? 'A guardar…' : 'Guardar'}
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={locked || approve.isPending}
                  onClick={() => approve.mutate()}
                >
                  {approve.isPending ? 'A aprovar…' : 'Guardar e aprovar'}
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={remove.isPending}
                  onClick={() => {
                    if (window.confirm('Apagar esta fatura e o ficheiro?')) remove.mutate()
                  }}
                >
                  Apagar
                </button>
              </div>
            </form>
          )}
        </section>
      </div>
    </>
  )
}
