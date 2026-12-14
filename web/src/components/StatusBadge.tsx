import { STATUS_LABEL, type InvoiceStatus } from '../types'

export default function StatusBadge({ status }: { status: InvoiceStatus }) {
  return <span className={`badge badge-${status}`}>{STATUS_LABEL[status]}</span>
}
