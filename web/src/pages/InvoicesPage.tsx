import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import StatusBadge from '../components/StatusBadge'
import UploadBox from '../components/UploadBox'
import { STATUS_LABEL, type Invoice, type InvoiceStatus } from '../types'

function money(invoice: Invoice) {
  const data = invoice.data
  if (!data?.total) return '—'
  return `${data.total} ${data.currency ?? ''}`.trim()
}

export default function InvoicesPage() {
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState<InvoiceStatus | ''>('')

  const { data: invoices, isPending, error } = useQuery({
    queryKey: ['invoices', filter],
    queryFn: () => api.list(filter || undefined),
    // Enquanto alguma fatura está a ser processada, volta a perguntar à API a cada 2 s.
    refetchInterval: (query) =>
      query.state.data?.some((i) => i.status === 'processing') ? 2000 : false,
  })

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const results = await Promise.allSettled(files.map((f) => api.upload(f)))
      const failed = results.filter((r) => r.status === 'rejected')
      if (failed.length > 0) {
        throw new Error(`${failed.length} de ${files.length} ficheiro(s) não foram enviados`)
      }
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['invoices'] }),
  })

  const approvedCount = invoices?.filter((i) => i.status === 'approved').length ?? 0

  return (
    <>
      <UploadBox onFiles={(files) => upload.mutate(files)} busy={upload.isPending} />
      {upload.error && (
        <p className="errors" role="alert">
          {upload.error.message}
        </p>
      )}

      <div className="toolbar">
        <h1>Faturas</h1>
        <div className="toolbar-actions">
          <label>
            Estado{' '}
            <select value={filter} onChange={(e) => setFilter(e.target.value as InvoiceStatus | '')}>
              <option value="">Todos</option>
              {(Object.keys(STATUS_LABEL) as InvoiceStatus[]).map((status) => (
                <option key={status} value={status}>
                  {STATUS_LABEL[status]}
                </option>
              ))}
            </select>
          </label>
          <a className="btn btn-primary" href={api.exportUrl()}>
            Exportar CSV (aprovadas)
          </a>
        </div>
      </div>

      {isPending && <p>A carregar…</p>}
      {error && (
        <p className="errors" role="alert">
          Não foi possível carregar as faturas. A API está a correr?
        </p>
      )}
      {invoices && invoices.length === 0 && (
        <p className="empty">Ainda não há faturas. Faz upload da primeira.</p>
      )}

      {invoices && invoices.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>Ficheiro</th>
              <th>Fornecedor</th>
              <th>Nº</th>
              <th>Total</th>
              <th>Estado</th>
              <th>Avisos</th>
            </tr>
          </thead>
          <tbody>
            {invoices.map((invoice) => (
              <tr key={invoice.id}>
                <td>
                  <Link to={`/invoices/${invoice.id}`}>{invoice.filename}</Link>
                </td>
                <td>{invoice.data?.supplier_name ?? '—'}</td>
                <td>{invoice.data?.invoice_number ?? '—'}</td>
                <td>{money(invoice)}</td>
                <td>
                  <StatusBadge status={invoice.status} />
                </td>
                <td>{invoice.warnings.length > 0 ? `⚠ ${invoice.warnings.length}` : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {approvedCount === 0 && invoices && invoices.length > 0 && (
        <p className="hint">O CSV só inclui faturas aprovadas. Abre uma fatura e aprova-a.</p>
      )}
    </>
  )
}
